# Fixed-boundary coding-agent submissions

Each arm had a fresh native coding session, the same [task and development
checker](../../agent_trial.py), workload, compiler and ABI, and the resource
caps in [the prospective protocol](../../protocol.md). The tools varied.
The direct arm had no migration assistant, one arm could run Rust Anything
6.1.0 and the third could run the pinned MorphProof. The agents did their
own optimization. All three independently submitted similar specialized
loops. This compares assistance for a fixed translation, not region discovery.

[Submissions](submissions.json) records source digests and the first build
and comparison of each arm. [Resource accounting](accounting.json) includes
self-reported work. Token and machine costs are unavailable. [First
evaluation](first/failure.json) failed before scoring any arm. The reference
memory worker timed out. The untouched [workload](workload.json) and
partial [receipt](first/evaluation.json) remain here. Replications must
use these hashes and report their own outcomes separately. PyPNG's MIT
notice applies to the filter implementations in this directory.

Run the [agent replay workflow](../../../.github/workflows/agent-replay.yml)
on a trusted checkout or follow its shell steps locally. Use the exact
frozen revision of the Python engine and evaluator, and a new output
directory. The script regenerates the input after checking every submission.
The replay compares that input byte for byte with the first one. Build
receipts and per-call ledgers are uploaded with each run.

A separate [local replication](replication/evaluation.json) completed with
the original 90-second worker limit and byte-identical inputs after the
first local timeout. Each native implementation passed the 240 component
probes, five fresh images and rollback. Wall-time ratios were extremely
unstable on this shared machine. CPU ratios were 15.10× direct, 15.18×
with Rust Anything and 14.59× with MorphProof. Use the Linux replication
when examining the paired workload measurements. Neither host establishes
a general ranking.
