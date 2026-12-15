# Where did a Rust boundary help?

A whole-application comparison changed which code was worth moving. In the
PyPNG workload, moving all four scanline filters together delivered **17.03×**
the original in-process decode speed. Replacing just the hottest filter delivered
**1.73×**. On the NumPy workload, the fused, borrowed map reached **5.73×**.
The original telemetry search kept Python. **None of the two prospective
repository selections switched.** The three coding agents produced nearly
the same speed on their common task.

These are small, purposive experiments. The public development set includes
real PyPNG and python-qrcode modules and two constructed applications. All
development challenges were visible. There is no claim of general speedup,
research priority, complete repository translation or formal equivalence.

[Direct library comparisons](direct.md) later tested the chosen plan
against Pillow, optimized NumPy or SciPy in the same timing pairs. That
separate run also recorded the actual Python and Rust paths for every
request and the costs of 81 development trials.

A separate [prospective test on four scientific images](scientific.md)
found a 13.15× PyPNG entry speedup, 2.89× ratio of full worker medians,
and a 1.30× advantage for Pillow over the selected plan. The earlier
[ten palette images](external-darwin/README.md) made zero native calls.
Both are input studies on the same known application.

## Reproduce and check

From the repository root, run `python -I experiments/check_results.py`.
This standard-library [checker](../check_results.py) recomputes paired timing
gates, matches policy choices to plans, checks submission and holdout
hashes, and verifies the earlier compressed records. It does not compile
or rerun the subjects. To do that, use the [commands](../README.md) and
revision for the relevant experiment.

| Record | Revision or inputs | What is available |
| --- | --- | --- |
| [First hosted run](github-first.json) | [Frozen revision](https://github.com/nazeeh111/MorphProof/commit/5ee7abe76fcfd535175f46464035cea171e61cf7) | [Run 49445261740](https://github.com/nazeeh111/MorphProof/actions/runs/49445261740), first check notices, limited to ten per job |
| [Replication](github-replication.json) | [afbf02a](https://github.com/nazeeh111/MorphProof/commit/afbf02a68b6d28e41704e2705849d2fadf64eed7), identical evaluator hash | [Paired samples](https://github.com/nazeeh111/MorphProof/actions/runs/49451652016), plan charges, RSS, slower requests, [agent replay](https://github.com/nazeeh111/MorphProof/actions/runs/49451652237) |
| [First repository holdouts](holdout/README.md) | [Prospective protocol](../protocol.md) | Exact source files, workload, selection and failure records |
| [Agent task](agents/README.md) | [Pinned evaluator](https://github.com/nazeeh111/MorphProof/blob/5ee7abe76fcfd535175f46464035cea171e61cf7/experiments/agent_trial.py) | Frozen submissions, development attempts, resource accounting, local timeout and fresh input |
| [Local panel](local-panel/README.md) | Earlier 0fb3efc development engine | Compressed raw worker ledgers, generated source, failed QR run and library timeout |
| [Later experiments](github-extensions.json) | [3841c74](https://github.com/nazeeh111/MorphProof/commit/3841c745d3fe38f57753939c494d8f05f953e734) | [Six development cases](https://github.com/nazeeh111/MorphProof/actions/runs/49460658275) with per-request routing, copies, retained Python frames and two additional lowerings |
| [Development diagnostics](development/README.md) | Original engine, Rust Anything, JS, TS and repair | Raw local results, failures and minimized witness |

GitHub jobs also upload time-limited artifacts. This checkout includes the
public check records and local raw ledgers separately. The first run's
reported ratios cannot be recalculated from its check notices. Later
paired records support fresh timing checks. The per-policy charges and
selections in those historical notices do not include the development
measurements needed to reconstruct them independently. The hosted ZIP files
were inaccessible from the development environment. The first hosted
notices lack complete policy histories. Later measurements are labeled
replications even when the outcomes look similar.

## Whole-entry measurements

Python measurements start at the public call after import and attachment
in a fresh worker. The first call is included. Each worker executes one
ordered list with no additional Python warmup pass.

Numbers are original time divided by candidate time. The statistic is the
median of five alternating **paired** ratios. It can differ from dividing
two medians. Require four wall-time wins and at least 1.05× on both elapsed
and CPU time. The protocol marked at least 1.5× as substantial. A candidate
also needs compatible observations, native execution and successful rollback.

| Public development workload | First joint | First CPU | Replication | Existing library, first run |
| --- | ---: | ---: | ---: | ---: |
| [PyPNG, 3 images](../../examples/png) | 17.03× | 16.97× | 18.61× | Pillow 8.72× |
| [QR, 4 messages](../../examples/qr) | 1.46× | 1.46× | 1.49× | No equivalent mask policy tested |
| [Signal, 3 arrays](../../examples/array) | 5.73× | 5.61× | 5.38× | NumPy with reusable output 2.74× |
| [Meter, 6 calls](../../examples/telemetry) | Keep | — | Keep | SciPy 2.29× |

Three of four development selections passed the whole-workload gate.
Two reached the substantial threshold. The QR scoring functions were
**written by hand**. That row measures placement of existing Rust and
generated bindings. Two successful cases used generated algorithm code.
Each library comparison has its own paired original. The alternatives are
checked on the same calls. There is no direct paired Rust-versus-library
race in these first rows. See the [later direct experiment](direct.md). In particular, importing SciPy and allocating an array
for tiny calls has a real cost. A faster library may be the better choice.

Between the freeze commit and afbf02a, the source tree under `src`, all
examples, the panel, agent and holdout scripts, alternatives and dependency
pins were unchanged. The CI reporting code changed. The engine digest
covers the application implementation and four core modules. It does not
cover timing scripts, fixtures, tools or environment.

The replication ran on shared Linux x86-64 runners with CPython 3.12.16,
Rust 1.99.1, NumPy 2.3.5, SciPy 1.16.3 and Pillow 12.0.0. Each row below
shows original → selected implementation. Latency covers the entire list
of requests. Throughput divides request count by median service time.

| Replication | Workload ms | Calls/s | Peak RSS MiB | Median worker ms |
| --- | ---: | ---: | ---: | ---: |
| PyPNG | 32.220 → 1.727 | 93 → 1,737 | 33.6 → 33.6 | 103.6 → 82.3 |
| QR | 22.789 → 15.429 | 176 → 259 | 31.9 → 31.9 | 122.9 → 127.4 |
| Signal | 1.562 → 0.287 | 1,921 → 10,458 | 47.3 → 48.7 | 111.7 → 116.5 |
| Meter to SciPy | 1.391 → 0.615 | 4,314 → 9,751 | 44.2 → 113.6 | See raw records |

Count the small calls too. The 1×8 image, the singleton and nonfinite
signal inputs, and five of six meter calls with SciPy regressed. A cold QR
or array invocation including worker startup lost despite faster service.
Worker time includes input transport, import, observation and teardown.
It approximates evaluation cost, not the launch time of a deployed server.
RSS includes the interpreter, libraries and harness. It is not isolated
Rust heap usage. Python allocation deltas miss some native allocations.

The SciPy comparison's median full worker duration rose from 73.2 ms
to 417.9 ms while service time fell. Import costs matter on short-lived
processes.

### Search and build costs

The panel reuses the first physical observation for an identical plan.
Each policy is charged full preparation and every attempt it consulted.
The physical total includes evaluation and the library alternative.
Library installation, queueing, source inspection and untimed human work
are outside these totals. Check [the procedure](../panel.py) before
comparing runs.

| Replication | Plans tested / proposed | Compiler s | Joint charge s | Fixed charge s | Whole panel s |
| --- | ---: | ---: | ---: | ---: | ---: |
| PyPNG | 11 / 22 | 0.121 | 5.734 | 5.762 | 22.059 |
| QR | 8 / 12 | 0.196 | 24.788 | 24.788 | 64.974 |
| Signal | 15 / 48 | 0.474 | 6.573 | 6.561 | 30.381 |
| Meter | 16 / 26 | 0.090 | 4.277 | 4.235 | 18.593 |

How much repeated work would recover the search cost? Divide the joint
charge by the median of five pairwise differences in workload latency.
Rounding up gives **189** PNG workloads, **3,303** QR workloads and
**5,177** signal workloads. This assumes a persistent process and the same
input mix and savings. It excludes independent acceptance, installation
and development effort. The outermost heuristic reached the same QR and
signal selections for 9.088 s and 2.311 s respectively.

An [installed-wheel exercise](consumer/README.md) verified the generated
overlay, native counters, offline replay and live state handling in
separate environments. A second meter study passed compatibility and
kept Python after losing on elapsed time.

## Which choices mattered?

The [replicated policy records](github-replication.json) allow up to four
attempts per policy. Hottest and outermost are one-shot heuristics. Ranked
singles get the same cap as joint search.

| Policy | PyPNG | QR | Signal | Meter |
| --- | ---: | ---: | ---: | ---: |
| Joint and fixed | 18.61× | 1.49× | 5.38× | Keep |
| Hottest single | 1.69× | Keep | 4.29× | Keep |
| Outermost single | 1.69× | 1.49× | 5.38× | Keep |
| Ranked by self time | 1.60× | Keep | 4.29× | Keep |
| Ranked by inclusive time | 1.60× | 1.49× | 5.38× | Keep |
| Exclude fused callers | 18.61× | 1.16× | 4.80× | Keep |
| Exclude borrowing | 18.61× | 1.49× | 4.86× | Keep |

The four-filter PNG choice beats every single-function policy here.
The QR caller and signal pipeline tied the outermost heuristic. The array
experiment favored fusion and borrowing. A whole-buffer-only policy made
the same selections. Feedback changed which plans were attempted but
**did not improve the final choice over fixed ordering**. Shared trials,
few tasks and uncontrolled scheduling limit the inferences.

The engine checks selected paths. The replication observed 164 Rust filter
calls across three images, 32 mask scoring calls and three signal map calls.
The PNG parser, decompression and assembly, QR mask search, signal reduction
and outer application code still ran outside the generated algorithms.
[Later traces](github-extensions.json) list retained staged frames by name. The hosted summaries at 3841c74
include aggregate native counters and rollback decisions. Per-request
routing was checked in the running evaluator. Those summaries alone cannot
establish which request executed a given symbol. Timed passes verify
native counts. The additional Python frame checks use profiled passes.
Uninstrumented dependencies, the Python adapter and paths outside the supplied
inputs remain outside that inventory. No repository was entirely retired.

## Prospectively selected source files

The [first evaluation](holdout/README.md) used a pinned revision before
opening either source. The mean implementation matched the six development
and ten fresh calls, then lost all five fresh timing pairs. The wall and
CPU ratios were 0.040× and 0.111×. Elapsed durations were noisy. The
direction of that decision agreed on both clocks. The subarray
function was unsupported and its declared integer input conflicted with
the registered float workload. It earns no compatibility credit. That
leaves **one valid API comparison, zero deployments from two selections**.
Neither case was an entire unseen application. The original MorphProof
could not lower either file. Its narrower schema did not admit the longest
mean inputs either.

## A different workload on the same application

The [second prospective experiment](external-darwin/README.md) froze
the method before selecting ten images from OpenMoji. Both groups matched
the original observations, but every one of the 2,904 scanlines bypassed
the four filters. **Zero native calls, zero deployments.** No Rust speedup
was scored. Pillow also matched and was slower on both groups in the
[hosted run](github-external.json). A successful decode on its own would
have given a misleading impression of migration coverage.

## Coding agents and tools

The three arms received the same source, interface, probes and command
limits. Only the assigned assistant tool varied. All passed development
on the first native build. The initial local reference memory run expired
before scoring. The [frozen replay](agents/README.md) checked the original
submission hashes, regenerated byte-identical inputs and tested each arm
on the same five unseen RGB images. All passed rollback and all 240
additional component checks per arm, with 272 native filter calls per
application pass. No independent defect was found in these submissions.

| Fixed four-filter boundary | Warm speedup | CPU | Rebuild s | Agent time, approx. | Shell calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct native agent | 14.17× | 14.11× | 0.409 | 680 s | 7 |
| Rust Anything assisted | 13.84× | 13.75× | 0.433 | 690 s | 7 |
| MorphProof assisted | 14.03× | 13.98× | 0.307 | 660 s | 8 |
| Pillow | 10.36× | 10.32× | — | — | — |

All used the same inherited coding model and effort, separate contexts,
30 minutes, 16 shell invocations and two development builds at most.
The direct submission was competitive. Comparing median candidate
latencies alone yields 3.659 ms direct, 3.696 ms with Rust Anything and
3.635 ms with MorphProof. The apparent leader changes with the statistic. Two smaller images regressed for
every Rust solution. No human intervention was reported in the three arms.
Shared host scheduling, exact internal model version, tokens, energy and
total costs could not be matched. The experiment is exploratory. It tests
a fixed boundary, not autonomous repository selection or the full Rust
Anything agent loop. The workload differs from the earlier panel.

The [prior tools job](https://github.com/nazeeh111/MorphProof/actions/runs/49445261740)
rebuilt the original kernel experiment and [Rust Anything's pinned
colorsys port](../rust-anything/README.md). CPython and that port each
matched 2,400 recordings, including 94 expected errors. The py2many run
tried five sources. Three translations exited successfully but their
standalone compilations failed. Two standalone compilations succeeded
after a failed translation. No row passed both steps. That is a probe of
this invocation, not a general verdict on the translator. The original
[development records](development/README.md) include a 398-case replay,
a real compiler error and a planted omission reduced to a singleton.
The seeded error is separate from the independent [review findings](../../docs/verification/application-review.md).

### How much did additional observations detect?

The later [observability ablation](../validation/README.md) applied 11
deliberate adapter defects to one compiled control. An approximate output
check caught one, exact returns and exception messages caught four,
adding object graphs, effects and state caught eight, checking execution
paths caught ten and exercising rollback caught all eleven. The unmodified
control passed. These are seeded defects chosen after development. They
do not count as independent agent failures or estimate a population rate.

## Typed arrays and an indexed JavaScript loop

In the [Node development comparison](node/README.md), Rust beat the
original typed-array map but lost to a short hand-written indexed loop
on median CPU time. The separate three-stage map also passed native
execution and rollback. These are restricted, pure arithmetic modules.
They do not establish a benefit on arbitrary JavaScript or TypeScript code.

## What changed after seeing the failures?

[The extension run](github-extensions.json) tests a later engine and public
inputs, separate from the holdout. A new placement fuses both maps into
the meter's ordered state update. Keeping state resident reached 1.86×.
Copying registers each time reached 1.67×. Split placement kept Python.
Six calls included a declared error. Native transfer counted 151,392 bytes
with resident registers and 151,552 with host registers. Both passed live
rollback. **SciPy reached 2.37×**, though it used more memory and five
individual calls regressed. The Rust results also regressed on those five
small calls. The 160-byte difference alone cannot explain a timing gap.

The subsequent [integer fold](../../examples/subarray/README.md) reached
5.42× over Python on corrected integer inputs. A NumPy prefix-sum algorithm
reached 5.65×. Three of four small-vs-large test calls regressed with Rust.
A faster large batch does not establish that switching is wise for an
interactive workload. The subsequent implementation changes do not alter
the two original results.

## Direct library comparison, first attempt

[The initial workflow](https://github.com/nazeeh111/MorphProof/actions/runs/49478272111)
completed the package check, Node, QR, translator and prior tools jobs.
The [six other panel jobs](first-direct-panel.json) failed in library
setup. A second lookup tried to index a list of dependency names with the
application name. [The regression test](../../tests/test_panel_alternatives.py)
reproduced the error on all four library implementations. The fix selects
the dependency list once and saves already measured outcomes before invoking
an alternative. Rechecking NumPy on real integer inputs produced 10
comparable worker results. The missing panel measurements remain unavailable
from this attempt.

[Completed check records](first-direct-completed-jobs.json) include the
first hosted indexed JavaScript comparison. The original map had a 2.32×
wall-time ratio versus Rust, but its paired CPU ratio was 0.84×. Against
the handwritten loop the Rust add-on failed both thresholds. These are
separate, longer timing groups than the migration screen. This example
is a good reason to benchmark the simplest adequate implementation first.
