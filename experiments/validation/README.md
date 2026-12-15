# Observability ablation

[Run the sensitivity experiment](../sensitivity.py) with
`python experiments/sensitivity.py runs/sensitivity`. This is a
developer-designed fault set. It tests the incremental value of checking
more than the returned numbers. It does not estimate how often a natural
defect occurs.

The source returns a new list and updates a live sensor. Three calls
exercise zero, ordinary arithmetic and a declared exception. Compile the
working Rust once, copy the same artifact for every condition and make
one controlled edit to each Python binding. The same unmodified reference
runs in a different worker. Each edit is checked against exactly the same
workload. An unmodified control goes through all seven stages. Stop at
the first observed discrepancy. Compare the three-phase sequence only
when earlier checks pass. Execution time is therefore unequal.

The deliberately weak comparison accepts nearby numbers
(`rel_tol=1e-5`, `abs_tol=1e-8`) and compares exception classes.
It is a measurement control. It is never used to authorize a migration.

| Cumulative checks | Defects detected out of 11 | Additional distinctions |
| --- | ---: | --- |
| Approximate outputs | 1 | Arithmetic error |
| Exact results and exception messages | 4 | Tiny perturbation, signed zero and wrong message |
| Argument and result graph | 6 | Unwanted mutation and returned input alias |
| Ordered effects | 7 | Extra stdout write |
| Registered state | 8 | Wrong persistent peak |
| Verified native routing | 10 | Python-only implementation and offsetting duplicate/skipped invocations |
| Actual rollback | 11 | No-op switch |

[Raw observations and costs](../results-v2/sensitivity.json.gz) use
the [3841c74 engine](https://github.com/nazeeh111/MorphProof/commit/3841c745d3fe38f57753939c494d8f05f953e734)
on Darwin arm64. The control passed all stages. These 11 deliberately
introduced defects are distinct from independently detected translation
failures. The ordered checks overlap, so the incremental counts depend on
the ordering. There is no effectiveness claim about a different defect set.
