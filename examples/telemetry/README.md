# Streaming meter

The entry takes a channel and a list of readings. It calibrates and
rectifies the samples, then updates a peak and a decaying level on the
same registered object. Empty updates raise a declared error. The
challenge includes a second channel, NaN, an error and a large batch.

Two alternative manifests use the **same** [Python application](meter.py).

- [Original search](application.json) considers maps, a combined preprocessing
  loop and a state update with host or resident registers.
- [Expanded search](fused.json) additionally considers processing a channel
  in one Rust call. The Python adapter retains the registry, instance
  creation and ordered result assembly. Rust takes the original samples
  and the object's two registers. It does not allocate intermediate lists.

```sh
morphproof migrate examples/telemetry/fused.json --workload examples/telemetry/probe.json --plans 4 -o runs/stream
morphproof workbench runs/stream
```

With a candidate decision, use the separate challenge.

```sh
morphproof accept runs/stream --workload examples/telemetry/challenge.json -o runs/stream-check
```

[The state transfer tests](../../tests/test_stream.py) check the actual
objects, errors, continuation after rollback and byte accounting. Run
`python experiments/panel.py stream runs/stream-panel --budget 4` to
compare against the split and host placements and the SciPy alternative.
This search extension followed the negative public development result.
It has no effect on that first outcome.

## Keep small calls in Python

[Mixed traffic](mixed.json) adds a 64-item entry threshold to the candidate
set. It uses separate inputs with two native-sized requests in each phase.
The remaining requests include short reads, keyword arguments and a
declared error. Each call still advances the same state at most once.

```sh
morphproof migrate examples/telemetry/mixed.json --workload examples/telemetry/mixed-probe.json --plans 4 -o runs/mixed
python experiments/panel.py mixed runs/mixed-panel --budget 4
```

If selected, use [the distinct challenge](mixed-challenge.json) with
`morphproof accept`. Inspect the measured route and `retained_requests`.
The fastest eligible plan can still be a full native entry or the original.
