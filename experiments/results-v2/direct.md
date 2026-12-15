# Direct comparisons after the original panel

[Run 49479216230](https://github.com/nazeeh111/MorphProof/actions/runs/49479216230)
used [b32fd23](https://github.com/nazeeh111/MorphProof/commit/b32fd23e0d12019843abe42eb7df5d1c5e9c9eba),
CPython 3.12.16 on Linux x86-64 and the [pinned library versions](../requirements-applications.txt).
All seven workloads are **public development examples**. They overlap.
The two additional meter rows share a source file. They do not count as
two additional applications.

These numbers belong to the linked revision. Later source checks reject
ambiguous NumPy bindings and conflicting list element annotations. Those
changes came after this run and did not influence its selections.

For each row with an eligible Rust plan and a compatible library, five
additional alternating timing pairs ran the chosen plan directly against
the library on identical fresh public calls. The library had to match
the same untouched reference observations. The Rust plan had to execute
the selected regions. No direct-comparison result was fed back into the
choice. The [earlier failed run](first-direct-panel.json) remains separate.

| Workload | Selected vs original | Selected time / library time | Library | Practical interpretation |
| --- | ---: | ---: | --- | --- |
| PyPNG RGB | 18.66× | 0.545 | Pillow | The selected path was 1.83× faster than Pillow |
| Signal | 4.27× | 0.614 | NumPy with reusable output | The fused path was 1.63× faster than the optimized library version |
| QR | 1.47× | — | No matched alternative | The supplied Rust scoring code helped |
| Original meter search | Kept Python | — | SciPy | No selected Rust candidate to compare |
| Fused meter | 1.89× | 1.002 | SciPy | The direct timing gate did not distinguish them |
| Mixed-size meter | 2.00× | 1.109 | SciPy | Review the simpler library path |
| Integer subarray | 4.17× | 1.063 | NumPy prefix sums | Review the simpler library path |

Column two divides original time by selected time. Column three divides
selected time by library time, so a value above one favors the library.
Both are medians of paired ratios. The library must clear both clocks and
four wins. Rounding can obscure the gate. See the
[actual measurements](github-audit.json).

## Reconstruct the choice

The [checker](../check_results.py) recomputes eligibility, winner and
expense from unique development trials and policy histories, then checks
the request durations and switch counts. The seven rows contain 81 physical
development trials shared among 77 policy histories. Fixed and adaptive
search made the same final selections in every row. One-shot outermost
ranking was cheaper when it chose the same boundary. There is no demonstrated
general advantage for the learning rule.

A 64-item cutoff on mixed telemetry kept `zero`, `below`, `second`,
`error` and `after` on Python. The entry crossed the Rust boundary only
for `at-cutoff` and `batch`. All seven requests were included in latency.
The development winner used resident state. Its fresh ratio was 2.00×,
below 2.11× for the plan without a threshold and 2.26× for the threshold
with host registers. These differences do not establish a reliable ranking.
In particular, a useful development policy can miss the fastest fresh plan.

## Node

The [handwritten loop](../alternatives/node-sensor.mjs) beat the native
add-on in all five wall-time pairs of the longer sensor comparison. The
paired CPU ratio of loop time over Rust time was 0.35. Two different
benchmarks matter here. The migration screen uses smaller groups. The
separate sensor comparison uses 16 passes of the identical calls per round.
The [three-stage chain](../../examples/node/cascade.mts) achieved a 9.30×
wall ratio and 9.22× CPU ratio against chained maps on this runner. The
indexed loop was tested only on the single-stage sensor.

## Evidence format

Use `python -I experiments/check_results.py` to inspect the checked-in
numbers. With a GitHub CLI configured for public reads, reconstruct the
named tables from Actions notices using
`python experiments/read_checks.py 49479216230 runs/records.json` in a
checkout with an existing runs directory. They are arranged by job.

- `development` maps plan IDs to trial records. In its pair arrays, columns
  are original elapsed, candidate elapsed, original CPU and candidate CPU
  in nanoseconds. Policies pay preparation plus the measured wall time
  of the trials in their ID lists. The setup record includes build time.
- `fresh` contains five pairs, per-call elapsed times, worker statistics
  and the profiled bridge. `trace` preserves cumulative native counts and
  per-request Python calls. Matrix columns follow the plan's member order.
  The three legs are native, original, native. The original workload's
  call counts and expected chunk counts are recorded separately. The
  checker also requires every selected symbol to return successfully on
  two distinct request IDs, with no increments on retained calls. The
  original evaluator additionally checked distinct input hashes and
  application returns. The compact tables omit those observations. The
  retained-frame summary lists up to eight frames by self time. The full
  worker ledgers are in the workflow artifacts.
- Each receiver tuple contains the declared class, weak identity number,
  native flag and equality labels for register digests before and after
  the operation. Equality labels are local to one trial. The live-transfer
  checks require the selected receiver to change across all three legs.
- `direct` compares the already chosen implementation to the library.
  The `roles` object defines the two sides. The separate alternative
  record compares the original directly to the library.
- In the portable Node comparison, each sample contains elapsed nanoseconds,
  CPU nanoseconds, full worker nanoseconds, RSS bytes and observed native
  calls. Timed calls include allocation and a checksum. Complete output
  observations run before and after timing.

The archived check tables provide evidence about specific finite
workloads. They cannot establish absent behavior in unobserved branches
or replace an independent execution. Earlier check notices at 5689e82
were clipped at 4,096 characters. The later job publishes bounded tables
and checks their sizes. Its measurements do not restore the missing ones.
