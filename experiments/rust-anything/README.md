# Rust Anything replication

Pin the [implementation and experiment fixtures](https://github.com/erkamyaman/rust-anything/tree/364522b84fa73233fee1b0fea95ea789bc3ee588)
and CLI v6.1.0. `batch_sweep.mjs` is the unmodified MIT driver by Erkam
Yaman and contributors. Its SHA-256 is
`89e86c5d4345bc950ce9afa44ce3d16e21f5a263487b33c448e80b34681fc672`.
The [license](LICENSE-MIT) applies to that file and the adapted decision rule.

```sh
git clone https://github.com/erkamyaman/rust-anything runs/upstream
git -C runs/upstream checkout 364522b84fa73233fee1b0fea95ea789bc3ee588
crate=runs/upstream/demo/real-world/python-colorsys-rs
python3.13 experiments/rust-anything/replay.py "$crate"
cargo build --manifest-path "$crate/Cargo.toml" --release --locked --target-dir runs/native
# Linux. Use .dylib as the source extension on macOS.
cp runs/native/release/libcolorsys_pkg_rs.so "$crate/python/colorsys_pkg_rs/_native.abi3.so"
python3.13 experiments/rust-anything/replay.py --native "$crate"
(cd examples/png && rust-anything profile --lang python --json . -- python run.py)
morphproof node examples/node/sensor.mts --workload examples/node/probe.json --challenge examples/node/challenge.json -o runs/node
node experiments/rust-anything/sweep.mjs runs/node
```

The original `colorsys` is from CPython 3.13, licensed by the PSF. The Rust
port and recording remain in the pinned upstream checkout. Rebuild before
loading the native module. `replay.py` separately compares each implementation
to the recording, including integer/float type, negative zero, NaN class and
exception text. It does not run upstream's gate or use a tolerance. Timing
there is descriptive, dominated by tiny calls. The sweep measures scalar
JavaScript against explicit packing, native mapping and checking all results.
The Node application measurements also include a typed-array JS baseline.
Those are different experiments. The published Three-rs timings are not
reproduced by a new scalar map workload.
