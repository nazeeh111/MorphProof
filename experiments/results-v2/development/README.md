# Development records on the local ARM64 host

These records use public, known development examples. They are not held-out
results. The local machine experienced highly variable scheduling delays.
Look at CPU as well as elapsed times. The process totals include cold
interpreter start, comparison, JSON and cleanup. A single timing is not a
general speed estimate.

- [Repair drill](repair.json) and [its source](../../repair_study.py) retain
  a genuine compiler diagnostic, a planted omission reduced to a singleton,
  and an exact scripted restoration. All builds and charges remain in
  [the ledger](repair-study.json). The final development decision was to
  keep Python.
- [CPython 3.13.2 replay](colorsys-python.json) runs the upstream recorded
  cases through the original Python functions. Exception pairs and normal
  returns have separate counts. This file alone does not check the Rust port.
- [Rust Anything analysis](qr-inventory.json) and [the profiler](png-profile.json)
  used the official Mac v6.1.0 binary. Absolute paths in its advice were
  replaced with `<checkout>`. The first attempted invocation used `python -c`,
  which that profiler treated as a filename. The reported run uses run.py.
- [Upstream sweep](node-sweep.json) compares per-item JavaScript with
  packed calls to our native map. [JS](js.json) and [TypeScript](ts.json)
  separately measure the typed-array API. These are paired samples from
  development runs, not a stable ranking of languages. The two source
  variants encode identical arithmetic.
- The original [recorded campaign](v1-replay.json) was replayed before
  changing the source. Absolute paths in its native receipt use placeholders. The native build on this machine used cached Rust
  1.100.0, a host LLVM library and cached PyO3 dependencies in an ephemeral
  build directory. The project's toolchain pin was kept for CI. Failed
  setup attempts included unavailable downloads, a missing compiler
  library and temporary-directory cleanup restrictions. See the
  [native result](v1-native.json) for the campaign and final build cost.
