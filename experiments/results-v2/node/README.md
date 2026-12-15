# One typed-array kernel and a three-stage map

These are development measurements on the shared Darwin arm64 host
(Node 24.14.0, Rust 1.100.0). The [TypeScript sensor](../../../examples/node/sensor.mts)
and [JavaScript pipeline](../../../examples/node/cascade.mjs) used the same
public inputs. A candidate was selected in both examples. Both passed
fresh observations, native counter checks, rollback and reactivation.
Each scalar function still runs in JavaScript when called directly.

[The additional comparison](loop.json) isolates an important choice.
With identical array calls, the hand-written JavaScript loop took less
median CPU time than either the map or the native add-on. The median
paired loop/Rust CPU ratio was 0.24. The loop used 3.35 ms median CPU per
timed group and Rust used 11.34 ms. The original map used 21.02 ms.
The one-million-item loop comparison is a separate run with more work per
sample than the migration screen. Wall-clock results are noisy and vary
greatly from CPU ratios. Keep these claims local to this fixture and host.

[Reproduction commands](../../../docs/node.md) and the
[stronger loop](../../alternatives/node-sensor.mjs) are public. The files
under sensor and cascade contain raw pairs, fingerprints, worker times,
build provenance and release decisions. Binaries are intentionally omitted.
