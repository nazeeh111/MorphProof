# An integer fold derived from a failed migration

The [original file](https://github.com/keon/algorithms/blob/bd1d152f9ec7331c69be662831610b003b10fc7a/algorithms/dynamic_programming/max_subarray.py)
and [MIT license](LICENSE) are unchanged. The first prospective attempt
failed on the chained assignment, and its float workload fell outside
the source contract. [That result remains a failure](../../experiments/results-v2/holdout/subarray/result.json).
This example is **subsequent development** using the actual integer API.

```sh
morphproof migrate examples/subarray/application.json --workload examples/subarray/probe.json -o runs/integer
```

Inspect the generated fold, register bounds and the cost of converting
the Python list. Only if the decision selects a candidate, run
`morphproof accept runs/integer --workload examples/subarray/challenge.json -o runs/integer-check`.
Small calls may be slower. A deployment must honor the nonempty, bounded
[integer domain](../../docs/regions.md#bounded-integer-folds) even if
Python accepts a broader set of values.
