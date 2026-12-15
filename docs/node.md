# JavaScript and TypeScript map migration

For Node 24+, macOS or Linux and a native Rust compiler. Run from a checkout
after installing MorphProof. Use either [the TypeScript module](../examples/node/sensor.mts)
or [the JavaScript module](../examples/node/sensor.mjs).

```sh
morphproof node examples/node/sensor.mts --workload examples/node/probe.json --challenge examples/node/challenge.json -o runs/node
node runs/node/check.mjs
```

The module has exactly two exported function declarations. A pure scalar
takes one number and returns arithmetic over that value, finite numeric
literals and `Math.abs`. The other returns `values.map(scalar)`. Use
`number` and `Float64Array` annotations in .mts files. Keep each return
expression on one line, with a semicolon. No imports, globals, decorators,
async code, classes, ambient effects, other types or dependencies. This path
uses [Node's built-in TypeScript support](https://nodejs.org/docs/latest-v24.x/api/typescript.html).
It does not type-check a TypeScript project.

Inputs are ordinary, fixed, attached Float64Array instances. The Rust
[Node-API](https://nodejs.org/api/n-api.html) add-on consumes one complete
typed array and returns fresh storage. Comparisons require unchanged inputs,
distinct result buffers, matching length and exact binary64 values including
the sign of zero and the class of NaN. Scalar arithmetic uses JavaScript
number semantics including division by zero. Outside the domain, no behavior
is promised. The scalar export and the original rollback path remain in JS.

Read `development.json`, `freeze.json` and `result.json`. Five alternating
process pairs per phase include warmup and fixed passes. Timed calls include
the adapter and output allocation. A checksum consumes the outputs in timing.
Separate observations hash complete canonical buffers. Replaying
`node check.mjs` checks the supplied workload against the current original,
checks the workload hash and stored observations, and exercises rollback
and reactivation. It checks the JavaScript adapter's counts against an
independent counter exported by the compiled Rust add-on. It is a compatibility check. It cannot
establish that a different host will also be faster. Use separate fresh
workloads after repairs. This path has no persistent application state or
cross-run challenge exposure ledger.

Import `adapter.mjs` in place of the source module for the explicit opt-in
route. It starts on the original. After a `candidate` decision, call
`enable()` to switch the array export and `rollback()` to switch it back.
Leave the original active for an `original` decision. Generated files run
locally on the build platform. The renderer, general npm projects, opaque
side effects and automatic source rewriting are outside this example.
