# 10 · Mitiq

**Mitiq** (Unitary Foundation) is the reference library for quantum error mitigation. Install with the `mitiq`
extra, which also brings Qiskit, Aer and `ply` (Mitiq converts Qiskit circuits through Cirq's QASM parser).

**Licence.** Mitiq is GPL-3.0; qversus is MIT. qversus does not bundle Mitiq: the adapter imports it only when the
`mitiq` extra is installed, and the extra is kept out of `all` and `dev`, so a default install never pulls GPL
code. MIT is compatible with the GPL, but software that distributes qversus together with Mitiq distributes a
combined work under GPL-3.0 terms. Mitiq 1.1 also pins `numpy<2.3`, `scipy<=1.17.1` and `cirq-core<1.7`, one
more reason to keep it apart. CI runs the Mitiq tests in a separate step, after the main suite, by installing the
extra on top of it.

## The adapter

**`noise-mitiq`** runs Mitiq's zero-noise extrapolation on the noise case, on the same device as the built-in
ZNE: `NoiseExecutor(p, seed)` in `qiskit_solvers`, an Aer density-matrix simulator with two-qubit depolarizing
noise p on every CX and p/10 on single-qubit gates, returning the exact noisy ⟨Z₀Z₁⟩. Mitiq takes the Qiskit
circuit, folds it with `fold_global` at the scale factors λ = 1, 3, 5 (U, U U† U, U U† U U† U), calls the
executor, and extrapolates with three factories:

| Factory | Model of E(λ) | Estimate of E(0) |
|---|---|---|
| `LinearFactory` | a + bλ, least squares | the intercept: (13/12) E₁ + (1/3) E₃ − (5/12) E₅ |
| `RichardsonFactory` | the quadratic through the three points | Lagrange at 0: (15/8) E₁ − (5/4) E₃ + (3/8) E₅ |
| `ExpFactory(asymptote=0)` | a e^(−bλ) | a, from a straight-line fit of log E(λ) |

The exponential model assumes ⟨Z₀Z₁⟩ decays to 0 at infinite noise. That holds for depolarizing noise, where the
state tends to the maximally mixed one; on a real device it is an assumption.

**The cost.** An extrapolation is a weighted sum (for the exponential fit, locally a weighted sum) of the
expectation values. With the same shots at every scale factor, its shot-noise variance is the noisy variance
times Σᵢ (∂E₀/∂Eᵢ)². The adapter computes the sensitivities by central differences (exact for the linear and
Richardson fits, which are linear in the Eᵢ) and reports that factor per factory. A residual bias bought with a
larger variance factor is paid back in shots.

| `value` field | Meaning |
|---|---|
| `ideal`, `noisy` | ⟨Z₀Z₁⟩ without noise and at λ = 1 |
| `mitigated`, `residual_mitigated` | the linear estimate (the same fit as `noise-qiskit`) and its distance to the ideal |
| `richardson`, `residual_richardson`, `exponential`, `residual_exponential` | the other two factories |
| `residual_noisy`, `best_factory` | the unmitigated error; the factory with the smallest residual |

`cost.variance_factor` holds the factor per factory (3 decimals), `cost.circuit_runs` the executor calls (three
per factory). `extra.zne` holds the expectation values, the estimate, sensitivities and variance factor per
factory at full precision, and the gate counts of the folded circuits Mitiq sent to the device.

## What it shows

With the same scale factors and a linear fit, Mitiq's estimate equals the built-in one: the expectation values
agree to 1e-12 and the estimates to 1e-6 (the issue's acceptance, tested on every instance); in practice they are
equal to the last bit. Mitiq's folded circuits have exactly 1, 3 and 5 times the CX count of the source.

| Instance | noisy | linear | Richardson | exponential | variance factor: lin, Rich, exp |
|---|---|---|---|---|---|
| p = 0.01, depth 1 | 0.9703 | 0.9973 | 0.9999 | 1.0000 | 1.458, 5.219, 1.610 |
| p = 0.02, depth 1 | 0.9412 | 0.9898 | 0.9995 | 1.0000 | 1.458, 5.219, 1.781 |
| p = 0.05, depth 1 | 0.8574 | 0.9459 | 0.9935 | 1.0000 | 1.458, 5.219, 2.460 |
| p = 0.01, depth 3 | 0.9321 | 0.9865 | 0.9993 | 1.0000 | 1.458, 5.219, 1.840 |
| p = 0.03, depth 3 | 0.8080 | 0.9077 | 0.9848 | 1.0000 | 1.458, 5.219, 3.067 |
| p = 0.05, depth 3 | 0.6983 | 0.8009 | 0.9460 | 1.0000 | 1.458, 5.219, 5.679 |

Why the exponential fit is exact here: depolarizing noise on a CX multiplies ⟨Z₀Z₁⟩ by (1 − p), and the p/10 noise
on the Hadamard does not reach ZZ (it shrinks the X component of qubit 0, which the CX turns into XX
correlations). The circuit has n = 1 + 2·depth CX, so E(λ) = (1 − p)^(nλ) exactly; the tests check the expectation
values against that closed form to 1e-10. A model that matches the noise removes the bias entirely; a polynomial
only approximates it, Richardson better than the straight line on every instance.

The variance factors say what the bias reduction costs. Linear and Richardson have fixed factors, 35/24 and
167/32: Richardson removes most of the bias at 3.6 times the variance of the straight line. The exponential factor
grows as the signal decays (from 1.6 to 5.7 across the instances), because the fit divides by the smallest
expectation values; at p = 0.05 and depth 3 it is already above Richardson's. That growth is the exponential
sampling overhead that makes mitigation a bridge and not error correction.

## When it is the right tool

Mitigating expectation values on real noisy hardware with a maintained, framework-agnostic library: folding
variants (global, gate-level, random), adaptive and exponential factories, and the other techniques Mitiq
carries (probabilistic error cancellation, Clifford data regression, dynamical decoupling). At classically
simulable sizes, as here, the exact value is free on a statevector simulator.

References: LaRose et al., Mitiq: A software package for error mitigation on noisy quantum computers, Quantum 6,
774 (2022), doi:10.22331/q-2022-08-11-774; Temme, Bravyi and Gambetta, Phys. Rev. Lett. 119, 180509 (2017),
doi:10.1103/PhysRevLett.119.180509; Endo, Benjamin and Li, Practical quantum error mitigation for near-future
applications, Phys. Rev. X 8, 031027 (2018), doi:10.1103/PhysRevX.8.031027; Giurgica-Tiron et al., Digital
zero-noise extrapolation for quantum error mitigation, arXiv:2005.10921 (2020).
