# PyPNG on four previously unused scientific images

**Pillow was the fastest option for this four-image workload.** The
generated Rust filters accelerated the existing PyPNG API by **13.15×**
after initialization. A direct comparison put Pillow **1.30×** ahead of
that hybrid at the same boundary. Each winner took all five pairs. If
the application can use Pillow with these semantics, evaluate that
simpler switch first.

[Protocol](../scientific-png.md) · [Frozen revision](https://github.com/nazeeh111/MorphProof/commit/e42691be6a745975e04b25cd86671993999b77a6) · [First hosted run](https://github.com/nazeeh111/MorphProof/actions/runs/49486715795) · [Raw check records](github-scientific.json) · [Independent pixel digests](independent-pixels.json)

## What changed

The earlier [ten OpenMoji images](external-darwin/README.md) skipped
every selected filter. That failure motivated a separate, purposive
workload using four familiar sample names. No file from this corpus was
examined before the protocol was committed. The runner tested two alternatives
on synthetic images and recorded its selection before checking out the
external files. The selected plan `74566245ebc3` used copied buffers for
four generated Rust filters. The alternative borrowed the buffers.

Both studies use a known decoder. This result measures **new inputs** to
that decoder. It does not establish translation of scikit-image or change
the [two original repository outcomes](holdout/README.md). The files are
from [scikit-image v0.24.0](https://github.com/scikit-image/scikit-image/tree/a160f384523ac70173d069954b7084bee79fb68e/skimage/data).
The data and attribution remain with [the upstream project](https://scikit-image.org/docs/0.24.x/api/skimage.data.html).
Only paths, numerical observations and digests are published here.

## Application cost

The platform was Linux x86-64, CPython 3.12.16, Rust 1.99.1 and Pillow
12.0.0. Each pair decodes all four images in order. A row is a distinct
comparison with its own baseline. Times are medians for one four-image
sequence. Throughput counts images per second. Speedups use the median
of five paired ratios. The two statistics need not divide exactly.

| Comparison, first to second | Entry ms | Images/s | Full worker ms | Peak RSS MiB | Elapsed ratio | CPU ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PyPNG to hybrid | 333.47 → 25.41 | 12.0 → 157.4 | 457.01 → 158.05 | 35.6 → 35.6 | 13.15× | 13.15× |
| PyPNG to Pillow | 335.71 → 19.17 | 11.9 → 208.7 | 460.02 → 146.46 | 48.1 → 48.1 | 17.38× | 17.37× |
| Hybrid to Pillow | 25.14 → 19.48 | 159.1 → 205.3 | 157.33 → 146.65 | 48.1 → 48.1 | 1.30× | 1.30× |

Full worker duration includes startup, staging, import, attachment,
serialization, observation and teardown. The ratios of worker medians
are **2.89×** for PyPNG to hybrid and **1.07×** for hybrid to Pillow.
RSS is the reported process high-water mark, including the interpreter
and harness. Equal reported values within each pair do not establish
equal allocation costs or a memory saving.

| Comparison | Median application module load ms | Median attachment ms |
| --- | ---: | ---: |
| PyPNG to hybrid | 9.978 → 9.998 | 0.001 → 10.259 |
| PyPNG to Pillow | 10.016 → 0.576 | 0.001 → 0.001 |
| Hybrid to Pillow | 9.797 → 0.588 | 10.106 → 0.001 |

**Reporting gap.** The [worker](../../src/morphproof/app/worker.py)
preloads Pillow and its PNG plugin before starting the module-load timer.
The worker total includes that work. The compact notices omit the separate
`dependency_ns` field from the raw workers, so this table cannot establish
Pillow's total import cost. The [original archive](https://github.com/nazeeh111/MorphProof/actions/runs/49486715795/artifacts/16853872181)
was listed but its download returned HTTP 403 during review. The separate
preload figure requested in the protocol remains unverified. To recover it
from a local copy of the artifact or a new run, take the median of
`dependency_ns` among `executions` with `mode` equal to `time`, grouped
by `side`, in `pillow-workers.json` and `direct-workers.json`. Keep
replication numbers separate from the first run. Subtracting medians
would give an unreliable estimate of this component.

| Fixed order | Image | PyPNG time / hybrid time | Hybrid time / Pillow time |
| --- | --- | ---: | ---: |
| 1 | astronaut, RGB 512×512 | 23.03 | 0.93 |
| 2 | camera, gray 512×512 | 7.43 | 1.99 |
| 3 | coffee, RGB 600×400 | 11.86 | 1.26 |
| 4 | coins, gray 384×303 | 6.49 | 1.97 |

The hybrid was faster for astronaut in the direct pairs. It always went
first in the sequence of images, so first-use costs could matter.
These per-image results do not justify a new per-image routing policy.

The development stage took 3.96 s, including 0.90 s of preparation, 0.14 s
for the build and two trials of 1.44 s each. The evaluation stage took
40.44 s, including the library comparisons and package checks. Both times
exclude the separate checkout and tool installation. At a difference of
about 308 ms between the original and hybrid entry medians, it would take
about 145 identical sequences to recover 44.40 s. This illustration omits
human time, machine costs and future changes in workload. It provides no
payback against the faster library.

## Coverage and rollback

The source and the compiled counters agree on **1,727 calls** per active
pass. The counts were 83 Sub, 99 Up, 616 Average and 929 Paeth. Each
selected function returned on at least two different images. The profiled
bridge reported 5,654,784 copied bytes for 1,884,928 decoded bytes.
`routing.still_python` lists the remaining frames. Parsing chunks, calling
zlib, dispatching rows and constructing the response stayed on the original
path. None of the four selected filter functions fell back to Python.

The Linux consumer saved pixel hashes before activation. It then compared
12 full return tuples to that original across activation, rollback and
reactivation. Python wrapper counts were 1,727 → 1,727 → 3,454.
The independent compiled counters came from the separate worker runs.
These four successful calls do not cover malformed-file exception paths.

A later [Mac consumer replay](consumer/scientific-darwin.json) checked
compiled counters and pixel hashes after **every** API call in one live
process, using borrowed buffers. Every original function was restored.
This is extra compatibility evidence on already exposed inputs.

A separate [standard-library decoder](../verify_pixels.py) reconstructed the original workload hash,
per-file filter histograms and every output digest using the
[PNG reconstruction rules](https://www.w3.org/TR/png-3/#9Filters).
That additional check was written after the experiment. It cannot affect
selection, prove equivalence on other files or establish a general speedup.

## Verify

Run `python -I experiments/check_results.py` in this revision to recompute
the choices, timing gates, counter histories and release observations.
For an independent decode, obtain the pinned Git objects and run the following.

```sh
git clone --no-checkout --depth 1 --branch v0.24.0 https://github.com/scikit-image/scikit-image.git runs/science-source
python -I experiments/verify_pixels.py runs/science-source > runs/pixels.json
diff -u experiments/results-v2/independent-pixels.json runs/pixels.json
```

To exercise a trusted PyPNG package from the [quickstart](../../docs/quickstart.md),
reuse the same data checkout with the following command.

```sh
python -I experiments/replay_scientific.py runs/delivery runs/science-source
```

The test verifies the selected filter subset, including zero compiled
increments on the original leg. It uses a fresh process and needs no
installed development engine. It does not change the package's acceptance.

For a separate timed replication use the [frozen procedure](../scientific-png.md).
Retrieve the public check records with
`python experiments/read_checks.py 49486715795 runs/hosted-scientific.json`.
The compact records contain all timing pairs. The full worker ledgers were
uploaded with the workflow and are subject to GitHub artifact retention.
