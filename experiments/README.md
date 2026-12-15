# Application experiments

[Read the measured results and limitations](results-v2/README.md).

For an external workload, see the [scientific image protocol](scientific-png.md)
and [the first run with independent pixel checks](results-v2/scientific.md).
The [palette image study](image-protocol.md) illustrates how an input
can bypass the entire chosen region. The scientific-image CI workflow
now runs only on explicit dispatch and checks out the original protocol
revision. Use that same revision for the shell procedure. Subsequent
compiler changes make old development studies intentionally incompatible
with the new engine.

Run from a trusted checkout. Pin a Python 3.12 environment with the
[comparison libraries](requirements-applications.txt), Rust 1.99.1 and a
native linker. Keep one CPU thread per numerical backend. Record any
version differences. The GitHub [application workflow](../.github/workflows/application-evidence.yml)
performs separate runs on fresh workers.

```sh
python -m pip install . -r experiments/requirements-applications.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python experiments/repair_study.py runs/repair
python experiments/panel.py png runs/panel-png --budget 4
python experiments/panel.py qr runs/panel-qr --budget 4
python experiments/panel.py array runs/panel-array --budget 4
python experiments/panel.py telemetry runs/panel-telemetry --budget 4
```

The PNG and QR fixtures use upstream projects. The meter and NumPy
workloads are purpose-built development cases. All examples and their
challenge files are public. Do not count these as unseen repositories.
The [Rust Anything experiments](rust-anything/README.md) pin the upstream
source, recording and reusable sweep component.

For **post-freeze development only**, the additional panel names
`stream` and `subarray` exercise [state fusion](../examples/telemetry/README.md)
and the corrected [integer domain](../examples/subarray/README.md).
Both have native library alternatives. Keep these separate from the first
holdouts and the original telemetry search.

## Interpret the panel

Each application gets one frozen source snapshot and build. The panel
interleaves policies and reuses the first measurement of each identical
plan. A policy receives feedback only on its own attempts. It is charged
the full preparation and measured execution cost of each trial it uses.
The budget is a maximum trial count. Small feasible pools can exhaust
earlier. These are counterfactual policy comparisons over shared measurements,
not independent training runs or equal measured wall times.

- `joint` adjusts scores using earlier residuals. `fixed` uses exactly the
  same plan pool and initial score without feedback.
- `hottest` and `outermost` choose one binding by exclusive or inclusive
  time. `ranked-self` and `ranked-outer` try single bindings and their
  representations under the same trial cap as joint search.
- `split` excludes fused callers. `copy` excludes borrowed bindings.
  `host` excludes persistent state. `no-batch` disables chunk-size search
  and uses the whole input. These restrictions only differ where applicable.
- A null selection keeps the original. A faster incompatible attempt never
  qualifies. `freeze.json` records all selections before loading the challenge.
  Each distinct selected plan faces a new comparison, timing and rollback.
  Report all decisions, including failed and unprofitable migrations.
- The [native alternatives](alternatives/README.md) are checked on the
  same application observations. A faster implementation with different
  results is a failed comparison.

`profile.json` and `fresh.json` contain the reference observations and
profiles. `development.json` contains raw pairs, ordered policy histories
and charges. `evaluation.json` contains fresh trials, the library alternative
and physical elapsed time. Analysis includes data conversion, transfers,
allocation, output construction, and separately reported harness and build
time. Wall time can be noisy on a shared runner. Consult CPU time, individual
requests and trial dispersion. Peak RSS includes the interpreter and imported
libraries. Traced allocation measurements include Python observation machinery
and omit some native allocations. No source port is considered cost-free just
because it was supplied in advance. The QR implementation was prepared by
hand. Human elapsed repair effort is unknown unless explicitly timed.

Later panels add a direct comparison when both the joint plan and a
library alternative pass the fresh workload. Five **additional** pairs
compare selected implementation time over library time. These results are
diagnostic only and do not feed back into placement. The `mixed` panel
uses different stream calls and optional entry-size dispatch. Use
`no-threshold` for its matched ablation.

The original v1 selector experiments remain in this directory. See
[the technical report](../docs/technical-report.md) for their distinct
questions and budgets.

## Frozen comparisons

[The prospective protocol](protocol.md) fixes new repository selections,
the coding-agent comparison, scope and budgets. [Local development
records](results-v2/development/README.md) include failed attempts, the
original campaign and packed versus individual Node calls. Their
development inputs cannot be used to claim unseen performance.
