# What to compare

The engineering question is whether measuring **connected computations,
representation, batch size and state together** can improve a migration
decision. Existing systems already do many parts of this. These sources
motivate experiments. They establish no priority or speed claim for MorphProof.

## Rust Anything

We inspected [revision 364522b](https://github.com/erkamyaman/rust-anything/tree/364522b84fa73233fee1b0fea95ea789bc3ee588),
version 6.1.0, including these parts of the implementation.

- [go.rs](https://github.com/erkamyaman/rust-anything/blob/364522b84fa73233fee1b0fea95ea789bc3ee588/src/go.rs)
  selects an outer portable hot path, can batch calls, rejects thin recordings,
  uses agent turns and can keep the original when the bridge loses.
- [gate.rs](https://github.com/erkamyaman/rust-anything/blob/364522b84fa73233fee1b0fea95ea789bc3ee588/src/gate.rs)
  and the [confidence guide](https://github.com/erkamyaman/rust-anything/blob/364522b84fa73233fee1b0fea95ea789bc3ee588/docs/verification-confidence.md)
  distinguish replay, fresh checks, ability to kill mutations, input coverage,
  stale artifacts and skipped checks. Reproducing a recorded defect only
  measures sensitivity to that defect.
- [Profile](https://github.com/erkamyaman/rust-anything/blob/364522b84fa73233fee1b0fea95ea789bc3ee588/src/profile.rs)
  and [bench](https://github.com/erkamyaman/rust-anything/blob/364522b84fa73233fee1b0fea95ea789bc3ee588/src/bench.rs)
  already address overhead. [Three-rs](https://github.com/erkamyaman/rust-anything/blob/364522b84fa73233fee1b0fea95ea789bc3ee588/docs/examples/three-rs/README.md)
  reports losing the scalar comparisons and winning on packed batches. Its
  renderer numbers have a different scope. The [published application runs](https://github.com/erkamyaman/rust-anything/blob/364522b84fa73233fee1b0fea95ea789bc3ee588/docs/real-world.md)
  separate warm work, CLI startup and fallbacks. They include slow ports,
  calls without defined behavior and recordings containing application errors.
  Neither a wrapper match nor a microbenchmark establishes application gains.
- The selection criterion in `decision.summary` adapts the five-pair,
  four-win, 1.05 threshold from the MIT [batch sweep](https://github.com/erkamyaman/rust-anything/blob/364522b84fa73233fee1b0fea95ea789bc3ee588/src/batch_sweep.mjs).
  Here the decision unit is a complete workload and CPU time must also
  improve. The JS experiment reuses the upstream component. Keep its
  [license](../experiments/rust-anything/LICENSE-MIT).

## Related approaches

[CloneCloud](https://www.cs.columbia.edu/~lierranli/coms6998-7Spring2014/papers/clonecloud_eurosys2011.pdf)
used profiling and optimization for application partitioning and migration.
[Numba's automatic parallelization](https://numba.readthedocs.io/en/stable/user/parallel.html)
includes fusion of array expressions. Comparisons need a strong native path
and a baseline that already batches. The question is the incremental value
of making and testing these choices together.

[RustRepoTrans](https://mingwei-liu.github.io/assets/pdf/ase2025rustrepotrans.pdf)
emphasizes repository dependencies and context. [Syzygy](https://arxiv.org/abs/2412.14234)
combines translation of code and tests with dynamic analysis. Keep the
reference, observation mechanism and final challenges separate from repairs.
[RustAssure](https://arxiv.org/abs/2510.07604) uses differential symbolic
testing in a different language pair. [Alive2](https://web.tecnico.ulisboa.pt/nuno.lopes/pubs.php?id=alive2-pldi21)
checks bounded refinement for LLVM IR. Enumeration of short input lists or
call sequences has far weaker coverage than solver-backed translation
validation. Neither justifies an unrestricted claim about a Python application.
[Performance regressions in C-to-Rust translation](https://arxiv.org/abs/2610.23044)
also motivate profiling and rechecking both behavior and cost after repairs.

See the [earlier evidence review](research.md) for the 0.1 compiler, selector
and applicable transpilers. Interpret support per task. A C-only translator
is inapplicable to Python. Tool unavailability, translation failure, slower
native code and a valid decision to keep the original are different outcomes.
