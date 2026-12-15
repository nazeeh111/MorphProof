# Prospective image workloads after the original experiment

This is a second, narrower prospective question. Does the same PyPNG
migration help with real, previously unused PNG files from an external
project? It is a workload holdout for a familiar application. It is not
an unseen source translation or a replacement for [the original two
repository outcomes](results-v2/holdout/README.md).

## Freeze and selection

Fix the application engine and examples at
`5689e8258b7c73edcdf0660d1883ca661496d7d7`, application method SHA-256
`98da85ef1d24e7e96d45acae50c4e048a545e08aa93dad24dc726423373a38c9`.
Use the first commit containing this specification for the harness and its
GitHub runner. The only prior corpus query is a Git HEAD lookup. The
[runner](../.github/workflows/external-workload.yml) must prepare and
record the choice before obtaining any external file names or bytes.
Use the original two PyPNG development fixtures, the default joint strategy,
two trials at most, and no edits. Preserve the initial receipt, including
a keep outcome. No alternate implementation may be substituted after
observing a holdout.

The external source is [OpenMoji](https://github.com/hfg-gmuend/openmoji)
revision `122132b88b586f31f75e50794908a81c9718314e`. Use all regular .png
blobs immediately under color/72x72 and color/618x618 as the two sampling
frames. Sort each by the SHA-256 of the UTF-8 path relative to the repo
root with forward slashes, breaking ties by path. Select the first six
small and first four large images. Read selected bytes without modification.
Verify Git blob IDs, PNG signatures, and recorded widths and heights.
Record source paths, byte lengths and hashes. Missing directories, LFS
pointers, invalid inputs, duplicates, unexpected modes, incomplete checks,
unavailable files or dependencies count as failures or incomplete rows.
Do not substitute images or combine the two groups. A transport error
before receiving any data may be retried with the same immutable objects.

## Observations and operating conditions

Use x86-64 Linux, Python 3.12 and the pinned application dependencies,
Rust 1.99.1 and a single numerical thread. Record actual versions. Run
`accept` once per group on the same selected build and distinct workloads.
The observation is width, height, channel count, all decoded row bytes
and the application's observable effects. Byte comparisons use SHA-256.
Exclude file acquisition, base64 materialization and harness observation
from service latency. Include parsing, zlib, filter routing, FFI, array
assembly and conversion. Report worker totals separately. Compare Pillow
on these identical inputs and record disagreement even if the native
candidate did not qualify. No metadata compatibility claim.

Apply the same five paired trials, dual-clock 1.05× threshold, four wall
wins and 1.5× substantial threshold as the first protocol. Require two
distinct successful inputs per selected region. Exact native and original
counts must match each request on the profiled and rollback paths, with
compiled counter checks also in timed runs. Insufficient selected-path
coverage is ineligible even if all visible results agree. Exercise both
switches and require the exported offline check if a candidate qualifies.
Keep all failures. Distinguish a fully measured keep from a timing
comparison withheld because of a validation gap. Do not pool replicates
or treat a rerun as the first result.

The [script](image_holdout.py) only reads selected image bytes. Public
records include provenance, numerical observations, timing and route
evidence. Redistribute no pictures, binary libraries or private paths
with those records. The underlying artwork belongs to the OpenMoji
contributors and remains in the pinned upstream repository.
