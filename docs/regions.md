# The application migration contract

A change is eligible for cutover only after the checked native build runs
the whole application on fresh inputs, passes observations and route checks,
survives rollback and improves paired application timings. Python keeps
serving until explicit activation. Treat this as a local development tool for
trusted code. Never run a comparison with live external effects.

## What crosses the boundary

The [survey contract](applications.md) applies. Regions are top-level symbols
in staged UTF-8 Python files. The surrounding code may use trusted Python
dependencies. Record their versions separately. Dependencies and entry globals
must be deterministic. No automatic reloading, dynamic rebinding, aliased
imports of replaced functions, monkey-patching, concurrency or reentrant
switches. The interface covers the declared positional and named calls.
Unsupported shapes are outside the contract. Every accepted shape needs
development and independent execution evidence.

| Kind | Interface | Lowering |
| --- | --- | --- |
| map | One built-in list of built-in floats to a fresh list | A single comprehension over the input with total binary64 arithmetic and abs |
| int-reduce | A nonempty list of at most 65,536 built-in signed 32-bit integers to an int | Explicit contract for bounded, ordered integer folds. See below |
| reduce | One float list to a built-in float | Ordered 0.1 reduction syntax, binary64, explicit exceptions |
| array | A native-endian, aligned, contiguous 1D NumPy float64 array to a fresh array | Elementwise arithmetic, np.square and np.abs under numpy.errstate(all="ignore"). The caller keeps NumPy reductions and their summation order |
| pipeline | Same-module nested calls to the supported functions | Fuse total maps with another map or an ordered whole-list reduction. Do not fuse observable exceptions across maps |
| state | A plain class with literal float initializers and update(self, values) over a float list | Ordered updates of 1–32 named fields, with an explicit registry and bound on the live instances |
| state-pipeline | A channel and list of floats | One checked map or map pipeline followed by a state update in the same Rust loop. Python retains the registry and result assembly |
| grid | A square built-in list of boolean rows, side 1–4096, with optional width | A handwritten Rust scorer provided in the manifest. Packs bytes and returns a signed 64-bit score |
| byte-loop | Stride, current bytearray, previous bytes or bytearray, output is current | Ordered in-place loop with checked signed 64-bit arithmetic, byte writes masked with 255. Stride is 1–65535, lengths are equal and 1–2³¹, and previous is distinct. Valid indices and no integer overflow are required |

For an array operation spelled with `np`, use one unambiguous top-level
`import numpy as np`. A conditional import, an assignment of an unrelated
object to `np`, or a rebound builtin can change the source operation.
The checker declines these cases. Ordinary and quoted `list[int]` annotations
require `int-reduce`. A declared float list conflicts with that integer
contract. These static checks do not resolve runtime aliases, arbitrary
type annotations or dependency modifications.

The Rust implementation uses typed slices and a small C ABI. Only the
generated bridge constructs slices. It requires valid, disjoint buffers
for each call, held alive through the call. The Python runtime holds the
GIL during Rust execution. External writers to array memory are excluded.
There is no retry on a panic, binding error or application exception.
Generated Rust uses checked integer overflow and no fast math. Out-of-domain
calls can raise a domain error or have other behavior. Only trusted edits
that respect the ABI and memory lifetime invariants are admissible.

## Objects and state

A state declaration maps a module-level registry name to its class, fields
in initialization order and maximum instance count. Keys are strings or
integers. Every live instance under test must be registered. The checker
assigns identities using weak references and records fields after each
call, even on exceptions. No subclasses, custom descriptors or introspection
of the instance dictionary. The rollback observer records the registered
receiver, field digests and backend around each update. A selected receiver
must remain registered at the observation points, survive the two switches
and change through updates on each leg. An unrelated object's changes cannot
qualify. Ordinary reads and writes of the declared
fields are supported.

The host plan copies registers on every call and commits them even when a
declared exception interrupts an update. The resident plan holds a contiguous
buffer per live instance, shared between Rust and Python through descriptors
and a weak table. Cutover is lazy on the next call. Rollback drains those
buffers into the same objects and restores methods without replaying a call.
Switch only at a quiescent point in one process. Process death, durable storage
and distributed exactly-once delivery are out of scope.

### Fusing a state update

An explicit [state-pipeline entry](../examples/telemetry/fused.json) accepts a
string or integer registry key and a list of built-in floats. The function may
first create a missing entry using the declared zero-argument constructor.
It looks up the class instance, calls its update on a named pure list map or
pipeline, and returns the scalar or an ordered record of literal string keys
to channel, result and register values. The entry, registry, stages and class
are defined in one module. Its map may depend only on each element. Each
traversal inside the update must visit the whole list in order. Indexing
and slicing would change the meaning of the fused input and are declined.
The class method is still available in Python for other callers. The public
adapter does one registry lookup and switches only this entry. The registry
must stay within its bound. Accepted workloads must exercise actual updates
on both sides of the switch. A channel lookup that fails before the selected
native region executes cannot earn coverage for that entry.

## Keeping small requests on the original path

An optional `entry_thresholds` list proposes up to four increasing positive
sizes, measured in input elements. Declare the numeric entry explicitly as
map, pipeline, array, reduce, int-reduce or state-pipeline. Each proposed
hybrid uses just that entry and a whole buffer. For example, a threshold
of 64 runs the original below 64 items and the native path from 64 onward.
The planner also tries the native path without a threshold. A threshold is
an additional candidate, not a requirement to switch. A normalized
argument length decides the path **before** the call. There is no retry.

Each workload must exercise the retained path and at least two distinct
successful native inputs. The checker uses sizes measured on the original,
counters in the Rust library and Python frame counts to check the paths
for each request. `retained_requests` lists case IDs and `retained:*` counts
the deliberately retained Python calls. The original function can appear
in the remaining frame list on those calls. The same object and register
semantics apply on both paths. Use `--strategy no-threshold` to exclude the
mixed plans. The [mixed example](../examples/telemetry/mixed.json) includes
cases on either side of the threshold.

## Operating limits

Optionally tighten the decision in the application manifest. For example,

```json
{
  "performance": {
    "min_speedup": 1.5,
    "max_request_slowdown": 1.1,
    "max_peak_rss_bytes": 134217728,
    "max_attach_ns": 20000000
  }
}
```

Each field is optional. Require the specified median paired ratio on both
wall and CPU time, at least 1.05. The slowdown limit is at least one and
compares each request's median paired latency ratio. The memory limit
applies to the maximum observed candidate worker RSS in timing runs.
The attachment limit applies to median candidate binding setup time.
A missing required measurement or exceeded limit disqualifies the trial.
Inspect `violations` in development and acceptance. These are sample
limits. They do not promise future tail latency or bound all allocations.

## Decisions and evidence

Each build is tested as an application. The joint strategy ranks observed
bindings by self time, positive changes in traced storage and a transfer prior, then adjusts predictions using
the residuals of earlier trials in the same run. This is an online heuristic.
The search includes individual bindings, siblings, split stages, fused callers,
copy/borrow, packing, whole buffers, chunks of 32 and 256 for elementwise maps,
and shared or host state where applicable. Fused callers cannot also replace their absorbed leaves. The planner does not promise the global optimum.

A compatible trial must show the same ordered observations, a consistent
native counter for every selected symbol, expected call counts, and no selected
Python implementation still running in the profiled candidate. Additional Python
execution remains in the report. Each profiled request records calls to staged
functions. The checker predicts the number of ABI calls for each chosen
batch size from the original request, including one call for an empty map.
Native counter deltas must match on each request. The middle leg of the
rollback exercise must execute the original code exactly as many times
as the reference did. A repeated call cannot offset a skipped one. Application time includes marshaling, FFI
and returned values. Five trial pairs alternate order in fresh workers.
Require at least four wins, a median wall-time ratio of at least 1.05 and a
median CPU-time ratio of at least 1.05. The qualifying candidate with the
lowest development median latency goes to a separate workload. Measure
cold process cost separately. A failed fresh check keeps the original active.

Record counterexamples and shrink only in development. Retain the full workload
and failed build. Do not change the contract, weaken tolerance or adjust a
candidate using the final answers while still calling those answers held out.
The comparison is finite. An exhaustive claim must enumerate a specific finite
domain. There is no formal equivalence claim.

## Direct built-ins in application regions

The application compiler additionally handles two-operand float min and max,
preserving the first operand on ties and unordered comparisons. It accepts
list truth tests and the float infinity literal idiom. Direct
`return sum(xs)` and `return sum(xs) / len(xs)` accept homogeneous built-in
float lists. A preceding empty-input guard with a literal supported exception
is permitted. The empty direct sum keeps its integer zero. An unguarded empty
average raises `ZeroDivisionError` with the integer division message.

A direct sum uses the CPython 3.10–3.11 ordered or 3.12–3.14 compensated
behavior of the generation runtime. A different summation model requires
regeneration. See the [Python change note](https://docs.python.org/3/library/functions.html#sum),
[CPython 3.12](https://github.com/python/cpython/blob/v3.12.13/Python/bltinmodule.c#L2608-L2641)
and [3.14](https://github.com/python/cpython/blob/v3.14.7/Python/bltinmodule.c#L2742-L2778).
The algorithm follows [Neumaier's compensated summation](https://doi.org/10.1002/zamm.19740540106)
and omits a zero or nonfinite correction on return. [The differential test](../tests/test_summation.py)
enumerates 12³ triples per supported run. Arbitrary iterable protocols,
mixed integers, start values, multiple axes, subclasses and other runtimes
are excluded. A source loop still executes in source order.


## Bounded integer folds

The [integer example](../examples/subarray/README.md) opts in to
`int-reduce`. The argument is a built-in list of 1–65,536 built-in ints,
each between −2³¹ and 2³¹−1. Booleans and subclasses are excluded.
`{"$i32":[1,-2,3],"repeat":8}` expands into 24 Python integers. The
binding packs four bytes per element and returns an eight-byte integer.
Inputs that violate the contract fail before crossing the ABI. There is no
assumption that ordinary Python integer arithmetic wraps.

The accepted body has optional initialization, a single loop and a final
return. Iterate over the input or its tail beginning at index one. A range
from zero or one to the input length can index the current item. Other
reads are limited to the first and last element. Expressions may use local
variables, integer literals, unary minus, addition, subtraction and binary
min or max. Chained stores evaluate the right side once. Rebinding the
input, built-ins or iteration variable is rejected.

For each intermediate, the compiler bounds the magnitude by a coefficient
times the maximum incoming register magnitude plus an offset. It adds
bounds for addition or subtraction and takes componentwise maxima for
min or max. It rejects coefficients greater than one. Thus the largest
offset bounds the increase per iteration. Initial magnitudes plus the
maximum iteration count times that offset must fit signed 64 bits. The
return expression is checked again with this bound. This conservative
test rejects some safe programs. It only checks arithmetic range.
[Native enumeration](../tests/test_integer_fold.py) covers all 3,905
lists of lengths one through five over −2, −1, 0, 1, 2 for four folds.
It provides no general translation proof.
