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
| reduce | One float list to a built-in float | Ordered 0.1 reduction syntax, binary64, explicit exceptions |
| array | A native-endian, aligned, contiguous 1D NumPy float64 array to a fresh array | Elementwise arithmetic, np.square and np.abs under numpy.errstate(all="ignore"). The caller keeps NumPy reductions and their summation order |
| pipeline | Same-module nested calls to the supported functions | Fuse total maps with another map or an ordered whole-list reduction. Do not fuse observable exceptions across maps |
| state | A plain class with literal float initializers and update(self, values) over a float list | Ordered updates of 1–32 named fields, with an explicit registry and bound on the live instances |
| byte-loop | Stride, current bytearray, previous bytes or bytearray, output is current | Ordered in-place loop with checked signed 64-bit arithmetic, byte writes masked with 255. Stride is 1–65535, lengths are equal and 1–2³¹, and previous is distinct. Valid indices and no integer overflow are required |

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
of the instance dictionary. Ordinary reads and writes of the declared
fields are supported.

The host plan copies registers on every call and commits them even when a
declared exception interrupts an update. The resident plan holds a contiguous
buffer per live instance, shared between Rust and Python through descriptors
and a weak table. Cutover is lazy on the next call. Rollback drains those
buffers into the same objects and restores methods without replaying a call.
Switch only at a quiescent point in one process. Process death, durable storage
and distributed exactly-once delivery are out of scope.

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
execution remains in the report. Application time includes marshaling, FFI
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
