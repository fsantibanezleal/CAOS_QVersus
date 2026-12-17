# Changelog

All notable changes to `qversus`. Format: newest first, grouped Added / Changed / Fixed / Removed. Versions follow
`X.XX.XXX` (major.minor.patch, zero-padded); `pyproject.toml` carries the PEP 440 form. Tags `vX.XX.XXX`.

## [0.02.000], 2026-12-17

### Added

- **Qulacs** (`statevector-qulacs`, extra `qulacs`, #19): the circuit the Qiskit solver builds, evolved by a
  second state-vector engine. Every Qulacs gate is a `DenseMatrix` taken from Qiskit's own matrix for that
  instruction, so no sign or qubit-order convention can differ; the result is the distance to Qiskit's final
  state and Qulacs' wall time. Applies to `single-qubit`, `interference`, `qft`, `grover`,
  `bernstein-vazirani` and `deutsch-jozsa`, and agrees with Qiskit to the trace's rounding on every instance.
- **BB84 key distribution** (`bb84`, fundamentals, six instances, #20): prepare-and-measure rounds with an
  intercept-resend eavesdropper on a fraction f of the rounds and a channel error p; sifting, the QBER with its
  standard error, the Shor-Preskill abort at 11 % and the secret-key fraction 1 - 2h(Q). `bb84-qiskit` takes
  the measurement statistics from a Statevector outcome table and traces one round; `bb84-classical` is a
  tapped classical wire, which no eavesdropper disturbs. The QBER matches the closed form f/4 + p - fp/2, and
  the protocol aborts exactly on the instances with Eve.
- **Compilation** (`compilation`, a seventh family, six instances: QFT-3, QFT-4, a Grover iteration, a GHZ chain
  with redundant gates, a ripple-carry adder, a random circuit; #21): compile to {CX, RZ, SX, X} and count CX,
  depth and gates. `compile-qiskit` (the level-3 pass manager), `compile-pytket` (new adapter, extra `pytket`:
  `FullPeepholeOptimise`, `AutoRebase`, `RemoveRedundancies`) and the gate-by-gate `compile-rebase` baseline
  (classical, NumPy decomposition rules). Every compiled circuit is checked to be the source unitary up to a
  global phase, with the compiler's final wire permutation applied, and is never worse than gate by gate: QFT-4
  from 18 to 12 CX, the GHZ chain from 8 to 4, the adder from 15 to 11.
- **OpenFermion** (`vqe-openfermion`, extra `openfermion`, #22): the VQE Hamiltonian rebuilt as a fermionic
  operator from PennyLane's Hartree-Fock integrals (`h2_integrals`, no PySCF) and mapped with Jordan-Wigner and
  Bravyi-Kitaev. Per mapping: Pauli terms, maximum and mean weight, one-norm, qubit-wise commuting measurement
  settings, the one-norm shot bound at chemical accuracy, the exact spectrum, and the VQE (Hartree-Fock plus one
  double excitation) run on OpenFermion's sparse operators. Both mappings give the FCI ground energy to 1e-15 on
  every bond length; Bravyi-Kitaev has the higher mean weight at 4 qubits but needs 3 measurement settings
  against 5.
- **Mitiq** (`noise-mitiq`, extra `mitiq`, #23): Mitiq's zero-noise extrapolation (global folding at 1, 3, 5;
  linear, Richardson and exponential factories) on the same Aer device as the built-in ZNE, with the shot-noise
  variance factor of each fit. The linear estimate equals the built-in one on every instance; the exponential
  factory is exact on this depolarizing noise, Richardson beats the straight line at 167/32 against 35/24 of
  the variance. **Mitiq is GPL-3.0**: the extra is never part of `all` or `dev`, and the README says what that
  means for software that distributes the two together.
- `NoiseExecutor` in `qiskit_solvers`: the noise case's Aer density-matrix device, shared by both ZNE
  implementations.
- Tests: 144 pass (88 at 0.01.000), including a missing-framework check for every new adapter.

### Changed

- The catalogue is twenty-two problems in seven families, 131 instances; `all` and `dev` add `qulacs`, `pytket`
  and `openfermion`.
- `noise-qiskit` runs through `NoiseExecutor`; its output is byte-identical.
- CI: the test job installs the `mitiq` extra after the main suite and runs the Mitiq tests (one step, no new
  job).

### Fixed

- The core-only CI job asserted exactly 20 problems and failed on `develop` once BB84 landed; it now checks that
  every module the catalogue lists registered with no framework installed.

## [0.01.001], 2026-10-07

### Fixed

- The Grover texts state the classical expectation (N+1)/(M+1), not "~N/2" (#15): the concept, the module
  docstring and every instance note, which now gives its own numbers (Grover's iteration count against the
  expected queries of a random scan). `Grover.optimal_iterations` is the formula the Qiskit solver runs; a test
  ties every note to the solvers' values. No value or cost changed.

## [0.01.000], 2026-10-04

### Added

- The engine, moved out of the QLab product repository (where it was an internal package, `qlab`) into its own
  repository and PyPI project, imports renamed `qlab.` to `qversus.`, with the fixes listed below.
  - `qversus.core`: seeded RNG and shot sampling, the `Trace` / `Step` schema (now `qversus-trace/1`, same
    shape as before), and the Qiskit step tracer.
  - `qversus.problems`: twenty formulations in six families, 119 instances.
  - `qversus.solvers`: adapters over Qiskit + Aer, PennyLane, Cirq, Stim + PyMatching, the classical baselines,
    and the opt-in IBM Quantum hardware adapter.
  - `qversus.registry`: self-registration, guarded adapter imports, the opt-in rule.
- Optional extras per framework (`qiskit`, `pennylane`, `cirq`, `stim`, `learn`, `hardware`, `all`, `dev`); the
  core depends on NumPy only.
- Tests: core (RNG, trace, bit order), registry (catalogue, a classical baseline and a quantum method per
  problem, the opt-in guard, a missing framework per adapter), and the physics checks of every problem against
  its closed form. 88 pass.
- Documentation wiki: architecture, the problem catalogue with per-problem parameters and result fields, one page
  per framework adapter, guides (quick start, adding a solver or a problem, releasing).
- CI (lint, tests, a core-only install check, repository guards, version coherence) and trusted publishing to
  PyPI.

### Fixed (against the code as it was in QLab)

- A missing framework registers none of its adapters: the PennyLane, Cirq and Stim modules caught their own
  `ImportError` and registered anyway; each now imports its framework at module top, like Qiskit (#2).
- Grover labels the marked item in counts-key order (highest qubit leftmost), so `found` and the trace's
  `extra.marked` are the key that holds the item's shots; they were reversed for every item whose bit string is
  not a palindrome (#3).
- The Grover classical baseline reports the expected queries of a random scan, (N+1)/(M+1), instead of one
  seeded draw (kept as `sampled_queries`), and the worst case N - M + 1 (#4).
- The Shor texts state Gidney (2025) as the paper does: fewer than a million noisy physical qubits running an
  error-corrected computation, not "fault-tolerant qubits" (#5).
- `Trace.write_json` writes the same LF bytes on every operating system (#6).

### Verified

- At extraction, before the fixes, the 119 instances run through this package with the seed and shot count of
  QLab's committed records: 113 reproduced every value, count, amplitude, Bloch vector and circuit exactly; the
  other 6 (the repetition code) had been recorded by an earlier version of the Stim adapter, and the package
  reproduced the original implementation's current output for them exactly.
- Re-run after the fixes: 107 of 119 identical. The six Grover instances differ only in the fixed fields (the
  classical queries on all six; the labels on `grover-3-2marked` and `grover-4-10`, the two whose item bit
  strings are not palindromes), and the six repetition-code records as above. Text fields, which include the
  Shor notes, are not compared.
