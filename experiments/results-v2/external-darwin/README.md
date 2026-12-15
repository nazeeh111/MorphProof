# Ten held-out images that bypassed Rust

The [protocol and harness were committed](https://github.com/nazeeh111/MorphProof/commit/f73d4cca33853e808907f996207e7a141a97d18c)
before fetching the file lists or image bytes. See [the sampling rule](../../image-protocol.md).
The hosted [Linux run](https://github.com/nazeeh111/MorphProof/actions/runs/49472461112)
and a separate Darwin arm64 run both selected the four copy-based filters
(`74566245ebc3`) on development inputs. The Linux development speedup was
14.71×. This is a workload holdout for the existing PyPNG application.

**Neither image group qualified.** All ten files were noninterlaced, 8-bit
indexed PNGs. [A separate scan](../../inspect_images.py) checked the chunk
checksums, decompressed each IDAT stream and counted every scanline prefix.
All [2,904 filter bytes](filters.json) were zero. [PyPNG returns early](../../../examples/png/png.py#L1452-L1455)
for these rows, before calling any selected filter. See the [PNG filtering
specification](https://www.w3.org/TR/png-3/#9Filters).

| Inputs | Python dispatcher calls | Selected native calls | Pillow / PyPNG speed ratio on Linux | Decision |
| --- | ---: | ---: | ---: | --- |
| 6 × 72×72 | 432 | 0 | 0.28× | Keep PyPNG |
| 4 × 618×618 | 2,472 | 0 | 0.77× | Keep PyPNG |

The speed statistic is median paired PyPNG time divided by Pillow time.
Pillow matched decoded bytes and lost all five Linux pairs per group. No
Rust latency, rollout or rollback result is claimed. The fresh profile's
observations matched, but zero calls entered Rust. The frozen evaluator
returned a coverage **error** before timing. The Actions job completed
because it captured that negative experiment. A later diagnostic reports
the same condition as incomplete and names the unused regions.

[Hosted notices](../github-external.json) contain the selection, the two
groups, Pillow pairs and outcome hashes. Local records in this directory
preserve [the frozen selection](selection.json), both
[small](72/accept/acceptance.json) and [large](618/accept/acceptance.json)
failures, profiles and worker timings. Both platforms matched input and
reference digests. Darwin used CPython 3.12.13 and Pillow 13.0.0 on a
shared host with substantial elapsed-time noise. Keep its performance
samples separate from the specified Linux experiment.

## Reproduce

Use the [workflow](../../../.github/workflows/external-workload.yml) or
the shell commands below in a trusted checkout with Rust 1.99.1,
CPython 3.12, a GitHub CLI configured for public repository reads and
an empty runs/images directory name.

```sh
git checkout --detach f73d4cca33853e808907f996207e7a141a97d18c
python -m pip install . -r experiments/requirements-applications.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python experiments/image_holdout.py prepare runs/images
python experiments/image_holdout.py evaluate runs/images
```

The post-run `inspect_images.py` script was added later. Run it from this
checkout against the saved directory using
`python -I experiments/inspect_images.py /path/to/runs/images`.

Credit for these inputs goes to the [OpenMoji contributors](https://github.com/hfg-gmuend/openmoji/tree/122132b88b586f31f75e50794908a81c9718314e).
The [upstream license](https://github.com/hfg-gmuend/openmoji/blob/122132b88b586f31f75e50794908a81c9718314e/LICENSE.txt)
applies to the artwork. These records include paths and digests only.
The input images remain upstream.
