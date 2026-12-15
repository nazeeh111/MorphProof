# Installed wheel and offline consumer

A fresh clone of [f73d4cc](https://github.com/nazeeh111/MorphProof/commit/f73d4cca33853e808907f996207e7a141a97d18c)
on Darwin arm64 supplied the tracked files for a wheel. The wheel's packaged
source and templates were checked byte for byte. The installed CLI used
Python 3.12.13. The consumer used Python 3.13.2 with no MorphProof
installation. Neither the portable runtime nor its caller needs an agent.

The system denied temporary directory removal in the checkout. A temporary
build directory allowed the wheel backend to finish. The first native build
failed because the system shell did not preserve the local compiler's LLVM
library search path. The installed entry point was run with its Python
interpreter directly. The study resumed with the failed attempt still in
its history. No new probes were substituted.

- [PNG offline comparison](png-offline.json) and [live activation](png-live.json)
  show three matching images and nine calls across three legs. The counter
  plateau of 164 → 164 → 328 verifies the original leg. Initializing from
  the import root found the expected four filters. Resuming the completed
  study returned the same decision.
- The separate [meter attempts](meter-study.json.gz) and [fresh
  comparison](meter-acceptance.json.gz) show why functional compatibility
  is insufficient. The selected resident plan passed live rollback and
  improved median CPU time by 1.57×, but elapsed time lost three of five
  pairs. Its median paired wall ratio was 0.79×. The original stayed active.
- A separate [hosted installation check](../github-packages.json) used the
  unthresholded meter workload and passed package replay and live switching.
  Native counts were 1 → 1 → 2. [Run the consumer](../../check_install.py)
  on a freshly exported application to check both the API and counters.

The raw local timings are affected by severe scheduling noise. See
[the main report](../README.md) for the named hosted measurements. This
folder includes no binaries or private build logs.

## Live replay on four scientific images

A [later clean checkout](https://github.com/nazeeh111/MorphProof/commit/274a260d40beb69d0d6ca9f8330147daadc04ab0)
built the installed 0.2.0 wheel on Darwin arm64. The public decoder entry
was discovered with `init`, then migrated with a two-plan budget. The
resumed study returned the same choice. The borrowed-buffer plan passed
the three-image public challenge, offline recheck and rollback in a
separate CPython 3.13.2 environment without MorphProof installed.

On the already exposed [four scientific images](../scientific.md), a
[second consumer test](../../replay_scientific.py) independently looked up
the compiled counters and recorded each output digest at the live API.
The [twelve-call trace](scientific-darwin.json) holds at 1,727 throughout
rollback and ends at 3,454. All four original callables were restored.
The generated Rust source digest matched Linux, where the selected plan
copied the buffers instead. These checks supply no new holdout or timing
result. The stable application boundary is `decode.read`. The test assumes
a trusted, unmodified package and a fresh process.
