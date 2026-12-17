"""OpenFermion adapter: the fermion-to-qubit mappings behind the VQE Hamiltonian.

The VQE problem's Hamiltonian is a fermionic operator before it is a qubit one. This adapter rebuilds it in
OpenFermion from H₂'s one- and two-electron integrals (PennyLane's Hartree-Fock, the same as `build_h2`, so
nothing depends on PySCF), maps it with Jordan-Wigner and with Bravyi-Kitaev, and reports what each mapping costs
a quantum computer: Pauli terms, their weights, the one-norm that bounds the shots, and the number of qubit-wise
commuting measurement settings. On each mapped operator it then runs the VQE the other adapters run (Hartree-Fock
plus one double excitation), with OpenFermion's sparse operators as the simulator, and checks the result against
the exact ground energy of that operator.
"""

from __future__ import annotations

import math
import time

import numpy as np

# Imported at module top on purpose: a missing OpenFermion (or PennyLane, which supplies the integrals) fails this
# import, and the guarded loader disables only this adapter.
import openfermion as of
from openfermion.chem.molecular_data import spinorb_from_spatial
from openfermion.measurements import group_into_tensor_product_basis_sets
from scipy.optimize import minimize_scalar
from scipy.sparse.linalg import expm_multiply

from qversus.problems.base import Instance, Problem
from qversus.registry import register_solver
from qversus.solvers.base import QUANTUM_SIM, Solver, SolverResult
from qversus.solvers.pennylane_solvers import h2_integrals

OPENFERMION_VERSION = of.__version__

N_QUBITS = 4                      # two spatial orbitals, two spins
OCCUPIED = (1, 1, 0, 0)           # Hartree-Fock: spin-orbitals 0 and 1 (orbital 0, alpha and beta) filled
CHEMICAL_ACCURACY = 1.6e-3        # Ha, 1 kcal/mol
MAPPINGS = {"jordan-wigner": of.jordan_wigner, "bravyi-kitaev": of.bravyi_kitaev}
GRID = 100                        # the same θ grid as the PennyLane VQE, then a bounded refinement


def h2_fermion_operator(r_bohr: float) -> of.FermionOperator:
    """H₂'s second-quantized Hamiltonian over four spin-orbitals (OpenFermion interleaves them: 2k is orbital k
    alpha, 2k+1 is orbital k beta)."""
    core, one, two = h2_integrals(r_bohr)
    one_so, two_so = spinorb_from_spatial(one, two)
    return of.get_fermion_operator(of.InteractionOperator(core, one_so, 0.5 * two_so))


def double_excitation() -> of.FermionOperator:
    """The anti-Hermitian generator T - T† of the double excitation from spin-orbitals 0, 1 to 2, 3; exp(θ(T - T†)) acting on
    Hartree-Fock gives cos θ |HF⟩ + sin θ |doubly excited⟩, which holds H₂'s exact ground state in this basis."""
    return of.FermionOperator("3^ 2^ 1 0") - of.FermionOperator("0^ 1^ 2 3")


def pauli_label(term: tuple) -> str:
    return "".join(f"{p}{q}" for q, p in term) or "I"


def pauli_stats(op: of.QubitOperator, seed: int) -> dict:
    """Term count, Pauli weights, one-norm and measurement settings of a qubit Hamiltonian; the identity is the
    constant offset, not a term to measure."""
    terms = {k: complex(v) for k, v in op.terms.items() if k}
    weights = [len(k) for k in terms]
    one_norm = float(sum(abs(c) for c in terms.values()))
    measured = of.QubitOperator()
    for k, v in terms.items():
        measured += of.QubitOperator(k, v)
    groups = group_into_tensor_product_basis_sets(measured, seed=seed)
    return {
        "terms": len(terms),
        "max_weight": max(weights),
        "mean_weight": round(float(np.mean(weights)), 4),
        "one_norm": round(one_norm, 8),
        "identity": round(float(np.real(op.terms.get((), 0.0))), 8),
        "measurement_settings": len(groups),
        # Term-by-term averaging needs at most (Σ|c|/ε)² shots for a standard error ε (Wecker et al. 2015).
        "shots_bound": math.ceil((one_norm / CHEMICAL_ACCURACY) ** 2),
        "_groups": [sorted(pauli_label(t) for t in g.terms) for g in groups.values()],
    }


def hartree_fock_index(mapping) -> int:
    """The computational basis state that encodes Hartree-Fock under a mapping: the one where every mapped number
    operator a†_j a_j reads the occupation of spin-orbital j. Found from the mapped operators themselves, so the
    Bravyi-Kitaev encoding is derived, not assumed."""
    diagonals = [np.real(of.get_sparse_operator(mapping(of.FermionOperator(f"{j}^ {j}")), N_QUBITS).diagonal())
                 for j in range(N_QUBITS)]
    hits = [i for i in range(2**N_QUBITS)
            if all(abs(diagonals[j][i] - OCCUPIED[j]) < 1e-12 for j in range(N_QUBITS))]
    assert len(hits) == 1, hits
    return hits[0]


def qubit_bits(index: int) -> list[int]:
    """OpenFermion orders basis states with qubit 0 most significant; this lists the bits by qubit."""
    return [(index >> (N_QUBITS - 1 - q)) & 1 for q in range(N_QUBITS)]


def run_mapping(fermion_h: of.FermionOperator, name: str, seed: int) -> dict:
    """Map, measure the cost, solve exactly, and run the VQE on one mapping."""
    mapping = MAPPINGS[name]
    qubit_h = mapping(fermion_h)
    h = of.get_sparse_operator(qubit_h, N_QUBITS)
    spectrum = np.linalg.eigvalsh(h.toarray())
    generator = of.get_sparse_operator(mapping(double_excitation()), N_QUBITS)
    hf_index = hartree_fock_index(mapping)
    hf = np.zeros(2**N_QUBITS, dtype=complex)
    hf[hf_index] = 1.0

    def energy(theta: float) -> float:
        psi = expm_multiply(theta * generator, hf)
        return float(np.real(np.vdot(psi, h @ psi)))

    thetas = np.linspace(-np.pi, np.pi, GRID)
    energies = [energy(t) for t in thetas]
    i = int(np.argmin(energies))
    best = minimize_scalar(energy, bounds=(thetas[max(i - 1, 0)], thetas[min(i + 1, GRID - 1)]), method="bounded",
                           options={"xatol": 1e-10})
    # θ and θ + π give the same state up to a sign; fold into (-π/2, π/2] so the angle tracks the physics.
    theta = float((best.x + np.pi / 2) % np.pi - np.pi / 2)
    stats = pauli_stats(qubit_h, seed)
    return {
        "qubit_operator": qubit_h,
        "spectrum": spectrum,
        "ground_energy": float(spectrum[0]),
        "vqe_energy": float(best.fun),
        "theta": theta,
        "hf_bits": qubit_bits(hf_index),
        "evaluations": GRID + int(best.nfev),
        "landscape": (thetas, energies),
        "stats": stats,
    }


@register_solver
class OpenFermionVQE(Solver):
    name = "vqe-openfermion"
    label = {"en": "VQE (JW and BK mappings) · OpenFermion", "es": "VQE (mapeos JW y BK) · OpenFermion"}
    framework = "openfermion"
    paradigm = QUANTUM_SIM

    def applicable(self, problem: Problem) -> bool:
        return problem.id == "vqe"

    def run(self, problem, instance: Instance, seed: int, shots: int) -> SolverResult:
        t0 = time.perf_counter()
        fermion_h = h2_fermion_operator(instance.params["R_bohr"])
        runs = {name: run_mapping(fermion_h, name, seed) for name in MAPPINGS}
        wall = (time.perf_counter() - t0) * 1e3

        jw, bk = runs["jordan-wigner"], runs["bravyi-kitaev"]
        gap = float(np.max(np.abs(jw["spectrum"] - bk["spectrum"])))
        mappings = {}
        for name, r in runs.items():
            s = {k: v for k, v in r["stats"].items() if not k.startswith("_")}
            mappings[name] = {**s, "ground_energy": round(r["ground_energy"], 10),
                              "vqe_energy": round(r["vqe_energy"], 10), "hf_bits": r["hf_bits"]}
        excited = math.sin(jw["theta"]) ** 2
        thetas, energies = jw["landscape"]
        step = max(1, GRID // 40)
        value = {
            "energy": round(jw["vqe_energy"], 6),
            "optimal_theta": round(jw["theta"], 6),
            "excited_weight": round(excited, 6),
            "qubits": N_QUBITS,
            "mappings": mappings,
            "spectra_agree": gap < 1e-9,
            "spectrum_gap": round(gap, 12),   # rounded so a baked result does not drift with the BLAS build
        }
        js, bs = mappings["jordan-wigner"], mappings["bravyi-kitaev"]
        return SolverResult(
            solver=self.name, label=self.label, framework=self.framework, paradigm=self.paradigm,
            value=value,
            cost={"wall_ms": round(wall, 1), "qubits": N_QUBITS,
                  "evaluations": jw["evaluations"] + bk["evaluations"],
                  "measurement_settings": js["measurement_settings"]},
            notes={"en": f"OpenFermion {OPENFERMION_VERSION}: VQE energy {value['energy']:.6f} Ha on both mappings "
                         f"(weight of the doubly excited determinant {excited:.3f}). Jordan-Wigner: {js['terms']} "
                         f"terms, mean weight {js['mean_weight']:.2f}, {js['measurement_settings']} measurement "
                         f"settings; Bravyi-Kitaev: {bs['terms']} terms, mean weight {bs['mean_weight']:.2f}, "
                         f"{bs['measurement_settings']} settings; same spectrum: "
                         f"{'yes' if value['spectra_agree'] else 'NO'}.",
                   "es": f"OpenFermion {OPENFERMION_VERSION}: energía VQE {value['energy']:.6f} Ha en ambos mapeos "
                         f"(peso del determinante doblemente excitado {excited:.3f}). Jordan-Wigner: {js['terms']} "
                         f"términos, peso medio {js['mean_weight']:.2f}, {js['measurement_settings']} "
                         f"configuraciones de medición; Bravyi-Kitaev: {bs['terms']} términos, peso medio "
                         f"{bs['mean_weight']:.2f}, {bs['measurement_settings']} configuraciones; mismo espectro: "
                         f"{'sí' if value['spectra_agree'] else 'NO'}."},
            extra={
                "engine_version": OPENFERMION_VERSION,
                "landscape": {"theta": [round(float(t), 4) for t in thetas[::step]],
                              "energy": [round(e, 6) for e in energies[::step]]},
                "pauli_terms": {name: sorted([pauli_label(k), round(float(np.real(v)), 8)]
                                             for k, v in r["qubit_operator"].terms.items())
                                for name, r in runs.items()},
                "measurement_groups": {name: r["stats"]["_groups"] for name, r in runs.items()},
            },
        )
