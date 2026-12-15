# Measuring an application

Use `morphproof survey` to answer a question before changing the program.
Which Python calls spend time together, and how much data would cross a
proposed boundary? Run this on a trusted repository only.

```sh
morphproof survey examples/png/application.json --workload examples/png/probe.json -o runs/png
```

The [decoder](../examples/png/README.md) is a complete upstream module with a
small application entry point. For your repository, place an
[application manifest](../examples/png/application.json) next to the import
root. List each local Python file the entry needs, including package
initializers. Only these files are staged. The `entry` is a synchronous
`module:function`. Optional `regions` name possible translation targets.
The profiler considers observed calls regardless of these hints. The library
entry point is `morphproof.app.survey(application_path, workload, output)`.

## Starting from a repository

`morphproof init PATH --entry package.module:call -o runs/draft` follows
ordinary absolute and relative imports from a Python import root, including
package initializers. It copies at most 256 local source files into a new
directory and writes an editable `application.json` plus `inventory.json`
with the file hashes, external imports, possible dynamic imports, supported
syntax hints and reasons for declined functions. It does not import the
application, install dependencies or modify the original tree.

Use `--include package.plugin` for another local module and
`--notice LICENSE` to copy a notice from the same import root. Both flags
are repeatable. The default effect declaration is pure. Specify
`--effects local` to permit the measured local effects described below.
The library equivalent is `morphproof.project.initialize(root,entry,output)`.
The draft may overinclude optional modules or miss runtime dependencies.
Review it before running the code. Implicit namespaces, symlinks, arbitrary
import hooks, dynamic code loading and data-file discovery are outside
the scanner's contract. Use a reviewed explicit manifest when necessary.

## Inputs and evidence

Each JSON workload is an ordered array of records. Supply unique string
`id`, positional `args`, optional `kwargs`, and, only when an exception is
required, `raises` with the exact fully qualified `type` and `message`.
Signature binding errors, unexpected exceptions, repeated error-only workloads,
and fewer than two distinct successful inputs stop the survey.

```json
[
  {"id":"positive", "args":[[1.0,2.0]]},
  {"id":"keyword", "args":[], "kwargs":{"values":[-0.0]}},
  {"id":"empty", "args":[[]], "raises":{"type":"builtins.ValueError","message":"empty"}}
]
```

Ordinary JSON values keep their types. Keys starting with `$` are reserved.
Use `{"$float":"nan"}`, `"+inf"` or `"-inf"` for nonfinite numbers,
`{"$bytes":"AAE="}` or `{"$bytearray":"AAE="}` for base64 bytes and
`{"$alias":0}` for the first positional argument, already constructed.
`{"$list":[1.0,-0.0],"repeat":10}` repeats a float list.
`$f64` in place of `$list` creates a one-dimensional NumPy float64 array.
Install NumPy in the same environment for that tag.
For [bounded integer folds](regions.md#bounded-integer-folds), use a list of
JSON integers or `{"$i32":[-1,2],"repeat":16}` for 32 elements.

Fresh workers check determinism across ordinary, profiled and allocation
passes. The saved observations cover ordered dicts, lists, tuples, scalar
types, exact binary64 values (signed zeros distinct, NaNs one class),
byte content by SHA-256, argument mutation, and object aliases between
arguments and results. Numeric arrays additionally record stride, length,
writeability and overlapping memory. Identity is tracked for containers
within a call, including detached mutable children. Declared state registries
add cross-call identity checks. Scalar identity, traceback, finalizers, unreturned private
state, concurrency, dependencies outside the snapshot, and native I/O are
outside this model. Python 3.10 may group methods with the same short name.
No finite survey establishes equivalence.

Each run gets a private temporary cwd. With `effects: "local"`, ordered text
writes to stdout and stderr, local file opens for writing, mkdir events and
the resulting tree of file hashes after each call are compared. File write
chunking and intermediate file content between observations are unobserved.
`pure` rejects those effects. Imports must be quiet. Python audit hooks refuse
common external writes, network connections and subprocess launches. **This
is not a sandbox.** Use disposable, offline dependencies. Never point either
side at a live account, queue or database. Results may contain the inputs.

## Reading survey.json

- `application_ns` times individual public calls without profiling. Worker
  totals include setup, observation and JSON transport.
- `graph` records observed Python frames, including generator resumptions.
  Self time subtracts nested tracked calls. Library and native time accrues
  to callers. Instrumentation can materially distort timings.
- Edge bytes estimate logical payload in each direction. A repeated buffer
  argument counts once per call. Numbers use eight bytes, UTF-8 strings
  their encoded length, arrays their buffer length and numeric sequences
  eight bytes per item using the first item as a type proxy. Boolean grids use the first row width as a proxy. Other objects
  count separately. These estimates are neither heap nor actual copy sizes.
- `traced_peak_bytes` is the Python allocation peak during the separate
  memory pass, including workload decoding and observation. The per-frame
  `positive_delta_bytes` sums positive changes in traced live storage over
  calls in this pass. It includes nested work, can count the same allocation
  more than once and misses memory freed within a call. It is a ranking
  signal, not an allocation total.
- `regions` enumerates connected groups of up to four of the twelve hottest
  frames, ranked by combined self time, then crossing bytes. It describes
  possible cuts. Measure the end-to-end implementation before switching.
