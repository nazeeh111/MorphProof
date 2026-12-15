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
