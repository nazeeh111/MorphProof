# Independent review of the application workflow

Two fresh-context coding agents reviewed the same pinned development
revision from systems and programming-language perspectives. Neither was
the implementation agent. These were bounded technical reviews by models,
with no independent human endorsement. The local Elephant–Goldfish packet
ID was `e50f43bc5bf956448c0a6b5c48ab0956adbbc6d7cbb6fbcc1fa18913f6dddbc0`.
The revision preceded the corrections below. The full local packet contains
development files and is not required by the tests.

The language reviewer read the contract, all application engine files, the
numerical lowerer and comparator and the application adapters. The systems
reviewer also exercised the original PNG workloads. Both used small
discriminating examples and test doubles. Neither compiled the Rust ports.
The native checks in this checkout were run separately.

| Finding | Change and check |
| --- | --- |
| Integer negation turned zero into negative zero | Negate integer intermediates before promotion. Run the native empty-length case in [review regressions](../../tests/test_review_regressions.py). |
| Python negative byte indices became large Rust indices | Normalize the offset in read_byte. Compare the delayed row and prior buffer. |
| Rebinding self ignored receiver semantics | Decline assignments and loop targets that replace the receiver. |
| A popped child could be mutated invisibly | Preserve original owners and observe disconnected children too. |
| A buffered file could change after the check | Compare the final directory tree from the parent after child exit. Pending writes invalidate the run. |
| Unrelated successes concealed an error-only port | Require native returns on two distinct successful application inputs for every chosen symbol. Compare independent ABI and Python counts. |
| A smaller witness could be a different bug | Require the same field, subpath, outcome category and invoked symbol set. Save the complete original probes too. Minimization can still stop at its budget. |
| Two activations could leave a native layer behind | Reuse the release router and reject overlapping wrappers. Verify the original callable and its counter after one rollback. |
| The next operation could hide a broken transfer | Observe identity and value bits on both sides of each switch, before any next call. A selected state class needs a live instance with changed values across all three legs. |
| The cost trace omitted errors | Record transfers and marshaling for declared exceptions. Time the whole entry separately. |
| Redundant fused/leaf choices consumed the budget | Exclude these combinations. Compare matched ranked baselines separately from the single-choice heuristics. |
| Acceptance could be retried until it passed | Record first exposure before execution. A replication cannot authorize packaging. This covers one cooperating study directory. |
| Aggregation hid losses on short requests | Report per-input timings, worker and activation costs. No general latency claim follows from an aggregate speedup. |

Both readers found gaps in the original acceptance model. The resulting tests include [state and numerical enumeration](../../tests/test_regions.py),
[release gates](../../tests/test_release_gates.py), [QR checks](../../tests/test_qr.py)
and [observable effects](../../tests/test_app_survey.py). The state test
enumerates 4³ input sequences and 2³ route schedules, totaling 512 traces.
The numerical test enumerates 8³ three-element inputs to a specific
map and ordered reduction. These are exhaustive within the named finite
sets. They provide no formal guarantee for other values, programs or schedules.

The reviewers agreed that the evidence did not establish research priority
or a general advantage over existing migration systems. A stand-alone
one-shot heuristic and an equal-budget search answer different questions.

## Review of the experimental evidence

Two additional independent, fresh-context model reviewers examined
[the comparison report](../../experiments/results-v2/README.md) and its
underlying records. They read only the pinned Stack+ packet
`798269dbb32ea789839cdf94d05275709e239dfaa7dcc08eedf4bf1116e6b724`,
which links to the original packet. The systems reviewer recalculated 37
paired timing summaries and checked 23 plan identities. The language
reviewer ran isolated Python checks against the pinned code and inspected
emitted Rust. Neither reran the complete applications. Packet verification
checks file integrity. It does not certify the measurements or replace
independent human review.

| Finding | Resolution |
| --- | --- |
| Conditional imports could bind min as max, or negation as abs | Decline ambiguous imports, wildcard imports, exception bindings and pattern captures before generating Rust. [Regression tests](../../tests/test_evidence_review.py) cover integer and stream entry points. |
| Changes to an unrelated object could count as live state transfer | Record the actual receiver identity, field bits and execution path around every monitored update. Require a common receiver to change on all three legs. A two-meter native test rejects an unchanged selected meter even while another meter changes. |
| Aggregate counts can hide a skipped request and a duplicate | Compare each observed entry with compiled counter deltas. Verify selected Python frames on profiled runs and all rollback legs. A timed call has a native count, without intrusive tracing of Python frames. |
| The results checker would accept an empty rollback record, a null state witness or a zero ABI count | Require positive counts, explicit successful rollback flags and a true live-state flag for a stateful plan. [Checker tests](../../tests/test_results_checker.py) exercise each missing or invalid field. |
| Historical notices lack complete development trials and request histories | Identify those limits for each revision. Later summaries record the trial measurements, preparation cost, request durations and route histories needed for an independent reconstruction. No new run can restore missing first-run samples. |
| Warm speedups can conceal setup costs, and a cheaper policy can tie the search | Report full worker medians, illustrative search payback, equal-plan policy costs and the direct agent's time. Keep the prospective failures separate from development extensions. |

The reviewers found no basis for ranking coding tools or claiming a new
general optimization method. A four-filter placement remained competitive
against the matched single-filter comparison even with copying on both sides.

## Review of the scientific workload

Two additional fresh-context model reviewers examined the [photo
report](../../experiments/results-v2/scientific.md), its protocol,
evaluation code and raw records at [274a260](https://github.com/nazeeh111/MorphProof/commit/274a260d40beb69d0d6ca9f8330147daadc04ab0).
The local Elephant–Goldfish packet ID was
`133070771fb00969ad2ae48bd0e919567c3e1de19a9fc93ed602294934ec14e9`.
The reviewers inspected only that packet. They did not rerun the migration,
download the image corpus or perform the independent pixel decode.

The systems reviewer reconciled all 15 timing pairs and their request totals.
The language reviewer also reconciled bound argument hashes, typed outputs,
seven active counter histories and the rollback legs. Both retained the
original performance ordering. Each found cases where the public checker
accepted an altered copy of the recorded data.

| Finding | Follow-up |
| --- | --- |
| A negative duration could be offset by a later request. Throughput and worker medians could be impossible. | Require positive individual durations, reconstruct throughput, and bound the full worker median below by the entry median. Full worker times and RSS remain reported summaries. |
| Matching totals could hide a fallback or a missing filter. | Bind every filter name and successful return count to the compiled calls and independent per-image census. Require no failures, fallbacks or coverage gaps. |
| A duplicated development plan, changed application hash, extra event or changed argument could pass. | Reconstruct both plans and the source manifest digest. Check the probe digest, bound inputs, typed alias graph, empty effects, state and copy volume. |
| The reported consumer counts were wrapper observations. Empty case counts were accepted. | Require four actual cases. A separate post-run consumer now checks per-call compiled counts and original function identity across both switches. |
| The Pillow import split was missing from the compact records. | Report the application-load component, full-worker comparison and unavailable preload split explicitly. The original experiment stays unchanged. |

The [regressions](../../tests/test_photo_records.py) exercise the altered
records. The [checker](../../experiments/check_results.py) reconstructs
arithmetic and consistency, with no independent guarantee of capture
authenticity. All of these verdicts apply only to the recorded inputs.
