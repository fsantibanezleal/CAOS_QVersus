"""Mitiq adapter: zero-noise extrapolation with the standard library, on the noise case.

Mitiq (Unitary Foundation) is the reference error-mitigation library. This adapter hands it the noise case's
circuit and the same Aer density-matrix device the built-in ZNE uses (`NoiseExecutor`), and lets Mitiq do the
rest: global unitary folding to the scale factors 1, 3 and 5, then three of its extrapolation factories. With the
linear factory it must reproduce the built-in fold-and-fit; Richardson and exponential show what a different
noise model buys, and what it costs in shot noise.

Licence: Mitiq is GPL-3.0. qversus does not bundle it; this module imports it only when the `mitiq` extra is
installed, and the extra is kept out of `all` and `dev`.
"""

from __future__ import annotations

import time
import warnings

# Imported at module top on purpose: a missing Mitiq (or the QASM parser its Qiskit conversion needs) fails this
# import, and the guarded loader disables only this adapter.
import mitiq
import mitiq.interface.mitiq_qiskit  # noqa: F401, Mitiq converts Qiskit circuits through Cirq's QASM parser (ply)
from mitiq import zne
from mitiq.zne.inference import ExpFactory, LinearFactory, RichardsonFactory
from mitiq.zne.scaling import fold_global

from qversus.problems.base import Instance, Problem
from qversus.registry import register_solver
from qversus.solvers.base import QUANTUM_SIM, Solver, SolverResult
from qversus.solvers.qiskit_solvers import NoiseExecutor, QiskitNoise

MITIQ_VERSION = mitiq.__version__
SCALE_FACTORS = [1.0, 3.0, 5.0]   # the built-in ZNE's λ = 1, 3, 5


def _factories() -> dict:
    """The three fits. The exponential one assumes ⟨Z₀Z₁⟩ decays to 0 at infinite noise, which holds for
    depolarizing noise (the state tends to the maximally mixed one) and is an assumption on a real device."""
    return {
        "linear": (LinearFactory(SCALE_FACTORS), lambda e: LinearFactory.extrapolate(SCALE_FACTORS, e)),
        "richardson": (RichardsonFactory(SCALE_FACTORS), lambda e: RichardsonFactory.extrapolate(SCALE_FACTORS, e)),
        "exponential": (ExpFactory(SCALE_FACTORS, asymptote=0.0),
                        lambda e: ExpFactory.extrapolate(SCALE_FACTORS, e, asymptote=0.0)),
    }


def sensitivities(extrapolate, values: list[float], h: float = 1e-4) -> list[float]:
    """∂(estimate)/∂E(λᵢ) by central differences. With the same shots at every scale factor, the estimate's
    shot-noise variance is Σᵢ (∂/∂Eᵢ)² Var(Eᵢ): Σᵢ (∂/∂Eᵢ)² is the factor ZNE multiplies the variance by. Exact
    for the linear and Richardson fits (both linear in the Eᵢ), second order in h for the exponential one."""
    out = []
    for i in range(len(values)):
        up, down = list(values), list(values)
        up[i] += h
        down[i] -= h
        out.append((extrapolate(up) - extrapolate(down)) / (2 * h))
    return out


def mitiq_zne(p: float, depth: int, seed: int) -> dict:
    """Run Mitiq's ZNE with every factory on one noise instance; full precision, for the solver and the tests."""
    qc = QiskitNoise._bell(depth)
    device = NoiseExecutor(p, seed)
    folded_ops: list[dict] = []

    def executor(circ) -> float:
        folded_ops.append({k: int(v) for k, v in circ.count_ops().items()})
        return device(circ)

    fits = {}
    for name, (factory, extrapolate) in _factories().items():
        start = len(folded_ops)
        with warnings.catch_warnings():
            # Mitiq warns that a short circuit cannot be folded finely; that matters for fractional scale
            # factors only. At the odd integers 1, 3, 5 global folding is exact whatever the length.
            warnings.filterwarnings("ignore", message="The input circuit is very short")
            estimate = float(zne.execute_with_zne(qc, executor, factory=factory, scale_noise=fold_global))
        values = [float(v) for v in factory.get_expectation_values()]
        d = sensitivities(extrapolate, values)
        fits[name] = {"estimate": estimate, "expectations": values, "sensitivities": d,
                      "variance_factor": float(sum(x * x for x in d)), "folded_ops": folded_ops[start:]}
    return fits


@register_solver
class MitiqNoise(Solver):
    name = "noise-mitiq"
    label = {"en": "ZNE (linear, Richardson, exponential) · Mitiq",
             "es": "ZNE (lineal, Richardson, exponencial) · Mitiq"}
    framework = "mitiq"
    paradigm = QUANTUM_SIM

    def applicable(self, problem: Problem) -> bool:
        return problem.id == "noise"

    def run(self, problem, instance: Instance, seed: int, shots: int) -> SolverResult:
        from qiskit.quantum_info import Pauli, Statevector

        p, depth = instance.params["p"], instance.params["depth"]
        t0 = time.perf_counter()
        ideal = float(Statevector(QiskitNoise._bell(depth)).expectation_value(Pauli("ZZ")).real)
        fits = mitiq_zne(p, depth, seed)
        wall = (time.perf_counter() - t0) * 1e3

        noisy = fits["linear"]["expectations"][0]
        est = {name: f["estimate"] for name, f in fits.items()}
        value = {"ideal": round(ideal, 4), "noisy": round(noisy, 4),
                 "mitigated": round(est["linear"], 4),
                 "residual_noisy": round(abs(ideal - noisy), 4),
                 "residual_mitigated": round(abs(ideal - est["linear"]), 4)}
        for name in ("richardson", "exponential"):
            value[name] = round(est[name], 4)
            value[f"residual_{name}"] = round(abs(ideal - est[name]), 4)
        value["best_factory"] = min(est, key=lambda k: abs(ideal - est[k]))
        vf = {name: round(f["variance_factor"], 3) for name, f in fits.items()}   # 3 decimals: stable bytes
        return SolverResult(
            solver=self.name, label=self.label, framework=self.framework, paradigm=self.paradigm,
            value=value,
            cost={"wall_ms": round(wall, 1), "qubits": 2, "noise_scales": [int(s) for s in SCALE_FACTORS],
                  "circuit_runs": sum(len(f["folded_ops"]) for f in fits.values()), "variance_factor": vf},
            notes={"en": f"Mitiq {MITIQ_VERSION}, global folding at λ = 1, 3, 5 on the same Aer device: noisy "
                         f"{noisy:.3f}; linear {est['linear']:.4f} (the built-in fit), Richardson "
                         f"{est['richardson']:.4f}, exponential {est['exponential']:.4f} against the ideal "
                         f"{ideal:.0f}. Shot-noise variance multiplied by {vf['linear']:.2f}, "
                         f"{vf['richardson']:.2f} and {vf['exponential']:.2f}.",
                   "es": f"Mitiq {MITIQ_VERSION}, plegado global en λ = 1, 3, 5 sobre el mismo dispositivo Aer: "
                         f"ruidoso {noisy:.3f}; lineal {est['linear']:.4f} (el ajuste propio), Richardson "
                         f"{est['richardson']:.4f}, exponencial {est['exponential']:.4f} frente al ideal "
                         f"{ideal:.0f}. Varianza del ruido de disparo multiplicada por {vf['linear']:.2f}, "
                         f"{vf['richardson']:.2f} y {vf['exponential']:.2f}."},
            extra={
                "engine_version": MITIQ_VERSION,
                "zne": {
                    "lambdas": [int(s) for s in SCALE_FACTORS],
                    "expectations": [round(e, 10) for e in fits["linear"]["expectations"]],
                    "fits": {name: {"estimate": round(f["estimate"], 10),
                                    "sensitivities": [round(x, 6) for x in f["sensitivities"]],
                                    "variance_factor": round(f["variance_factor"], 6)}
                             for name, f in fits.items()},
                    "folded_ops": fits["linear"]["folded_ops"],
                },
            },
        )
