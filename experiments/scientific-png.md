# Prospective PyPNG test on four scientific images

This additional study follows the [ten palette files](results-v2/external-darwin/README.md)
that never called a selected filter. It asks whether a different, explicitly
chosen application workload can justify activating a port. It cannot replace
the earlier results or estimate a population success rate. The application
is familiar. The external files are new. We are testing PyPNG on sample
inputs from scikit-image. We are not porting scikit-image.

## Fixed choice

Use the first public revision containing this document, its
[harness](scientific_png.py) and [workflow](../.github/workflows/scientific-png.yml).
Use the [application engine at 63924f2](https://github.com/nazeeh111/MorphProof/commit/63924f2363cd417d2370aa485541930288204682) with SHA-256
`f7c0f1b04705c7c9db01be3e92e2f9a4df09d4090a2618b10758ad9752b07b68`.
The harness checks the exact application and development input hashes.
The only pre-registration query to the data repository was a tag lookup.
The four names come from familiar scientific imaging examples. No scanline
counts, timings, image bytes or file listings informed this choice.

On Linux x86-64 with CPython 3.12, Rust 1.99.1 and the [panel dependencies](requirements-applications.txt),
run the original two synthetic development images through `migrate` with
the default joint policy, a two-trial cap, one generation and no edits.
Record the build, all development pairs, time spent and selected plan before
fetching any data. Do not choose a different plan after exposure.

Take exactly `astronaut.png`, `camera.png`, `coffee.png`, `coins.png` in
that order, under `skimage/data` at [scikit-image v0.24.0](https://github.com/scikit-image/scikit-image/tree/a160f384523ac70173d069954b7084bee79fb68e).
Read unmodified blobs, verify their Git identities and record SHA-256.
Use a single workload of four distinct images, one decode each. No
recompression, filtering, substitutions or dropped calls. Missing paths,
unsupported layouts, failures and timeouts count as incomplete. Record the
first run even if incomplete. A repeat is a replication. Only metadata,
digests and numerical results belong in the published records.

## Measurements and decision

- Independently check chunk checksums, decompress the IDAT streams and
  count filter prefixes for noninterlaced eight-bit scanlines. Require
  agreement with the source profile. Compare per-file route counts and
  compiled counters. A zero filter does no native work.
- Use `accept` without modifying its first-use gate. Require identical
  dimensions, planes, pixel byte digests, observed arguments, effects and
  exceptions. Each selected symbol must succeed on at least two distinct
  inputs. Check native, original and native sequences in one process.
- For each timing comparison take five alternating pairs over the whole
  ordered sequence. Include the first decode, allocation, bridge, row
  conversion and output construction. Require a median ratio of at least
  1.05 for elapsed and CPU time and four elapsed wins. Call a gain over
  PyPNG substantial only at 1.5 or more on both clocks. Report regressions,
  memory, import and worker costs separately. The timers exclude corpus
  checkout, initialization, input decoding from JSON and observation hashes.
- Always compare the original with Pillow. For a compatible selected plan
  with verified rollback, also compare it directly with Pillow on those
  same calls, using the existing [Pillow entry](alternatives/png.py).
  Preload the image plugin. Apply the same gates. A ratio of the selected
  time to Pillow time over one favors Pillow. If the library wins, report
  that even when Rust qualifies against PyPNG. No alternative is installed.
- On acceptance, build the package, recheck without the development engine
  and use the ordinary application API through activation, rollback and
  reactivation. Preserve the native counters and pixel hashes. No operational
  recommendation follows from a missing release check.

## Reproduction

Use a fresh checkout of the protocol revision. Install the project and the
pinned dependencies, set the thread limits shown in the workflow and run
the following commands. The data checkout is separate from the published
artifact. No scikit-image code runs.

```sh
python experiments/scientific_png.py runs/science
git clone --no-checkout --depth 1 --branch v0.24.0 https://github.com/scikit-image/scikit-image.git runs/science-source
python experiments/scientific_png.py runs/science --evaluate runs/science-source
```

The first hosted run defines the result. To recover its public notices,
run `python experiments/read_checks.py RUN_ID runs/science-report.json`.
The workflow also archives the complete trial and worker ledgers.
