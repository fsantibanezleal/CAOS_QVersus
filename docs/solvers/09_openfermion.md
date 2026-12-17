# 09 · OpenFermion

**OpenFermion** (Google Quantum AI, Apache-2.0) is the electronic-structure library for quantum computers: fermionic
operators, the fermion-to-qubit mappings and sparse linear algebra over them. Install with the `openfermion` extra,
which also brings PennyLane: the molecular integrals come from PennyLane's Hartree-Fock, so nothing depends on PySCF
(which does not build on Windows).

## The adapter

**`vqe-openfermion`** rebuilds the VQE problem's Hamiltonian as a fermionic operator and asks what each standard
mapping makes of it.

1. **Integrals.** `h2_integrals(R)` (in `pennylane_solvers`) runs the same Hartree-Fock as `build_h2` and returns
   the nuclear repulsion and the one- and two-electron integrals over the two STO-3G molecular orbitals.
   `spinorb_from_spatial` expands them to four spin-orbitals (OpenFermion interleaves the spins: 2k is orbital k
   alpha, 2k+1 is orbital k beta), and `InteractionOperator(core, h, ½ g)` is the second-quantized Hamiltonian
   H = E_nuc + Σ h_pq a†_p a_q + ½ Σ g_pqrs a†_p a†_q a_r a_s.
2. **Mappings.** `jordan_wigner` stores each occupation in its own qubit and carries the fermionic sign on a string
   of Z operators, so an operator on mode j has weight up to j + 1. `bravyi_kitaev` stores partial parity sums on a
   binary tree, so occupation and parity both cost O(log n) qubits.
3. **Cost of each mapped Hamiltonian.** Non-identity Pauli terms, their maximum and mean weight, the one-norm
   λ = Σ|c_i| (the identity coefficient is the constant offset, reported apart), the number of qubit-wise commuting
   measurement settings (`group_into_tensor_product_basis_sets`, with the run seed), and the shot bound
   ⌈(λ/ε)²⌉ for a standard error ε of chemical accuracy, 1.6 mHa, under term-by-term averaging (Wecker, Hastings
   and Troyer 2015).
4. **Exact answer per mapping.** The full spectrum of each mapped operator, by dense diagonalization of its 16 × 16
   sparse matrix.
5. **The VQE on each mapping.** The Hartree-Fock basis state is found from the mapped number operators (the one
   state where every a†_j a_j reads the occupation 1, 1, 0, 0), so the Bravyi-Kitaev encoding is derived, not
   assumed. The ansatz is exp(θ(T − T†)) with T = a†_3 a†_2 a_1 a_0, applied with `expm_multiply`; it gives
   cos θ |HF⟩ + sin θ |doubly excited⟩. The same 100-point θ grid as the PennyLane VQE, then a bounded Brent
   refinement around the best grid point. θ and θ + π give the same state up to a sign, so the angle is folded
   into (−π/2, π/2], and sin²θ is the weight of the doubly excited determinant.

| `value` field | Meaning |
|---|---|
| `energy` | the VQE minimum on the Jordan-Wigner Hamiltonian (the Bravyi-Kitaev one is the same) |
| `optimal_theta`, `excited_weight` | the folded angle and sin²θ |
| `mappings.<name>` | `terms`, `max_weight`, `mean_weight`, `one_norm`, `identity`, `measurement_settings`, `shots_bound`, `ground_energy`, `vqe_energy`, `hf_bits` (the Hartree-Fock state, bits listed by qubit) |
| `spectra_agree`, `spectrum_gap` | the two mapped spectra, compared eigenvalue by eigenvalue |

`extra.landscape` is the Jordan-Wigner energy against θ; `extra.pauli_terms` lists every Pauli string with its
coefficient per mapping; `extra.measurement_groups` lists the strings measured together in each setting.

## What it shows

On all six bond lengths both mapped ground energies equal the exact one to within 1e-15 Ha, the two spectra agree
eigenvalue by eigenvalue to within 5e-16 Ha, and the VQE reaches the ground energy to within 1e-15 Ha: one double
excitation spans H₂'s exact ground state in this basis. The tests hold the issue's
acceptance, 1e-8 against the classical FCI solver, per bond length and per mapping.

| R (Å) | E (Ha) | sin²θ | λ (Ha) | shot bound |
|---|---|---|---|---|
| 0.5 | −1.055160 | 0.005 | 2.324 | 2,109,703 |
| 0.74 | −1.137284 | 0.013 | 1.887 | 1,391,084 |
| 1.0 | −1.101150 | 0.031 | 1.575 | 969,029 |
| 1.5 | −0.998149 | 0.126 | 1.217 | 578,252 |
| 2.0 | −0.948641 | 0.288 | 1.058 | 436,974 |
| 2.5 | −0.936055 | 0.406 | 1.037 | 420,456 |

The weight of the doubly excited determinant grows from 0.5 % to 41 % as the bond stretches: Hartree-Fock stops
being a good reference, which is the static correlation that makes dissociation hard for single-reference methods.

The two mappings agree on the physics and differ on the cost, in a way that runs against the textbook headline at
this size. Both give 14 terms and the same one-norm (the mappings relabel the same operator, so the coefficients
are the same up to sign); Bravyi-Kitaev has the higher mean weight (2.57 against 2.29), because its O(log n)
advantage over Jordan-Wigner's O(n) only appears past a handful of qubits. It needs fewer measurement settings,
3 against 5: Jordan-Wigner's four XXYY-type strings pairwise conflict on some qubit and need a setting each, while
Bravyi-Kitaev's exchange terms pair up (X0 Z1 X2 with X0 Z1 X2 Z3, Y0 Z1 Y2 with Y0 Z1 Y2 Z3). Neither count is a
claim about larger molecules.

## When it is the right tool

Building fermionic Hamiltonians and comparing encodings before any circuit exists: term counts, weights,
one-norms and measurement grouping decide how many shots and how deep a circuit a chemistry problem will cost.

References: Jordan and Wigner, Z. Phys. 47, 631 (1928), doi:10.1007/BF01331938; Bravyi and Kitaev, Ann. Phys.
298, 210 (2002), doi:10.1006/aphy.2002.6254; Seeley, Richard and Love, J. Chem. Phys. 137, 224109 (2012),
doi:10.1063/1.4768229; Wecker, Hastings and Troyer, Phys. Rev. A 92, 042303 (2015),
doi:10.1103/PhysRevA.92.042303; McClean et al., Quantum Sci. Technol. 5, 034014 (2020),
doi:10.1088/2058-9565/ab8ebc.
