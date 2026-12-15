# Earlier development run, Darwin arm64

The local panel used the [0fb3efc snapshot](https://github.com/nazeeh111/MorphProof/commit/0fb3efc060dbeaa3177882816ce1d74a4538e500)
from before the prospective evaluation. Method hash
`27f69fd53fa884a1a638d3ae3d317d04f3a56802ce353733f1e6256d11d104a8`.
CPython 3.12.13, Rust 1.100.0, one numerical thread, shared host. Each
application was attempted once in sequence. Other development jobs ran on
this machine at the same time. These are raw traces of a noisy environment.
**Do not interpret the local wall-time ratios as stable gains.**

| Application | Trials observed | Outcome |
| --- | ---: | --- |
| PNG | 10 | Joint and fixed chose the four borrowed filters. Severe scheduling noise. |
| Array | 15 | Joint kept the original. The fixed and split choice failed to achieve the fresh speed criterion. |
| QR | 0 | Reference memory worker timed out after 90 seconds. |
| Meter | 17 | All policies kept Python. The separate library comparison timed out. |

The [file index](index.json) records exact uncompressed byte lengths and
SHA-256 digests. Use `gzip -dc png/development.json.gz` from this
directory to inspect any compressed trace. The development and fresh
records include raw timings and effects, including rejected attempts.
A successful deployment flag in this panel is an experimental decision.
It never switched an installed application. Recreate the bindings from
the original revision. No binaries are distributed in these records.
The [PyPNG license](../agents/LICENSE-PyPNG) applies to the PNG code here.
