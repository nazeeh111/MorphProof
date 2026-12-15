# Run a migration

Use a trusted local repository and Python 3.10 or newer. The application
compiler invokes a local Rust compiler in edition 2021 without fetching
crates. CI uses Rust 1.99.1. For the NumPy example install NumPy in the same
Python environment. Start with a fresh directory and sanitized workload.

## 1. Observe a real application

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python examples/png/run.py
morphproof survey examples/png/application.json --workload examples/png/probe.json -o runs/survey
```

The [fixture](../examples/png/README.md) starts at compressed bytes and
ends at the entire decoded image. The survey measures observed calls and
their payloads. Read [applications.md](applications.md) before writing a
manifest. Choose a normal synchronous entry point and declare every local
module it needs. The reference and candidate see separate source snapshots
and disposable working directories. Preload a trusted numerical dependency
with `dependencies` when needed. Recognized entries are `numpy`, `scipy.signal`,
`PIL.Image` and `PIL.PngImagePlugin`. Pin those versions in your environment.

For a different repository, `morphproof init` can draft a manifest and copy
the import closure to a fresh folder. The command reads syntax without
importing the project. Use a Python import root such as `src`, rather than
a repository's parent directory. The following command reproduces the
decoder's two-file snapshot.

```sh
morphproof init examples/png --entry decode:read -o runs/draft
morphproof survey runs/draft/application.json --workload examples/png/probe.json -o runs/draft-survey
```

Review `inventory.json`, including optional imports, dependencies and
syntax hints. Static discovery does not establish validity for a given
input. Edit the draft manifest before execution when needed. Changes in
the original repository require a new snapshot.

## 2. Compare alternatives

```sh
morphproof migrate examples/png/application.json --workload examples/png/probe.json --plans 4 -o runs/png
morphproof workbench runs/png
```

Open `runs/png/workbench.html` locally. Select an attempt, compare CPU and
elapsed time, inspect per-input regressions or filter call edges. The
remaining Python table covers profiled application frames, not native
dependencies or all code that the repository could run. Edit a copy of
the candidate, download it and use the resume step. Workbench files embed
source and observations. Treat them as private until reviewed.

Use `--prepare-only` to stop after the survey and source generation, before compiling.
A fresh migration also runs its own survey. `study.json` describes the
selection, build attempts, failures, counts, profile, trial order and timings.
`plans.json` records the search space. Omitting `regions` tries supported
top-level functions. Specify mappings when the contract needs reviewed
boundaries. Partial translation keeps all other modules in Python.
Use the optional [operating limits](regions.md#operating-limits) to reject
short-call slowdowns, high setup cost or excess memory. An explicit
[size policy](regions.md#keeping-small-requests-on-the-original-path) also
lets you consider keeping small inputs on the original path.

## Compare a library alternative before accepting

A faster Rust region can still be a poor choice if a maintained library
already does the work. With Pillow installed, run the following on the
development probes of the PNG study.

```sh
morphproof compare runs/png --alternative experiments/alternatives/png.py --preload PIL.Image --preload PIL.PngImagePlugin -o runs/pillow
morphproof workbench runs/png --comparison runs/pillow
```

Use `morphproof.app.compare(study, alternative, output, preload=[...])`
from Python. Supply a trusted Python file that can replace the entry module
at the same import path. It must implement the public function and preserve
the declared state roots, effects and observable behavior. Supported
additional preloads are the same as for the main study. The reference
source tree stays unchanged. The alternative runs only in temporary workers.
A private copy of the alternative and a JSON report are stored in the new
comparison directory.

The incumbent is the selected plan or, on a keep decision, the original
application. The alternative must agree with the untouched reference on
every observation. Both sides run separate profile and memory passes
followed by five alternating timing pairs. The report names both roles.
A ratio above one favors the supplied alternative. `review-alternative`
means it passed the timing gate and declared operating limits. This is
advice based on development calls. The command cannot authorize release
or replace the separate acceptance step. A mismatch records the failing
side and complete first discrepancy.

## 3. Repair and resume

If a build fails, read the Rust diagnostics in the attempt. If a comparison
fails, inspect `mismatch` and `witness`. A witness may retain an entire
prefix when call history matters. Check `reproduced` before using it.
Edit **only** `runs/png/edit/port.rs` or `runs/png/edit/bindings.py`.
Keep the declared ABI, numerical rules and buffer lifetimes unchanged.

```sh
morphproof migrate examples/png/application.json --workload examples/png/probe.json --resume -o runs/png
```

Resume reuses a matching completed build and keeps the original search
settings. Changed implementation files create a new attempt. Failed builds
remain in the ledger. An interrupted plan restarts with its previous entry
marked interrupted. Incomplete initialization without a study requires a new
directory. If the source, manifest, probe workload or engine has changed,
start another study. There is no need for a hosted agent. See the optional
[agent bridge](integrations.md).

## 4. Check fresh inputs

Continue only when the development decision is `candidate`. If the decision
is `original`, the current application still runs as supplied. Both decisions
can exit successfully. An attempted search with no compatible plan exits 1.
Invalid inputs or compilation errors exit 2.

```sh
morphproof accept runs/png --workload examples/png/challenge.json -o runs/png-check
morphproof workbench runs/png --evaluation runs/png-check
```

If the fresh calls bypass a selected region, the decision stays original
and `coverage_gaps` lists the missing targets. Record that failure. Testing
a different input mix requires a separate evaluation.

Check `status`, `decision`, `purpose`, `violations`, `retained_requests` and
`rollback` in the saved acceptance record. The evaluation pins the
build and measures a distinct input set. Repeated inputs in this study
produce a replication, ineligible for release. Exposure records are local
and mutable. They cannot establish global independence across machines or
study directories. The public example challenges are demonstration inputs.
For real independent evaluation, have a separate evaluator keep its cases
and expected observations unavailable during development.

## 5. Deliver and roll back

Only a passing, first-use evaluation with a useful measured improvement is
eligible. Package output contains trusted source, evaluation inputs, the
tested binary, standalone binding and a small offline replay engine. Confirm
redistribution rights for the application, dependencies and data.

```sh
morphproof package runs/png --evaluation runs/png-check -o runs/delivery
python -I runs/delivery/recheck.py
python -I experiments/check_install.py runs/delivery
```

On macOS the application library and Node add-on omit debug records
that can contain absolute toolchain paths. This happens during compilation,
before hashing and comparison. A new engine revision requires a fresh
study. Keep the old evidence with its matching engine. Review source,
workloads, diagnostics and binaries before distributing a package. The
compiler option does not remove arbitrary private data.

From the delivery directory, ordinary application imports start in Python.
The following example calls the same public API three times for demonstration.
A production request should be sent once.

```python
import base64, json
from pathlib import Path
import decode, mp_release

row = json.loads(Path("mp_release/workload.json").read_bytes())[0]
image = base64.b64decode(row["args"][0]["$bytes"])
original = decode.read(image)
router = mp_release.enable()
try:
    assert decode.read(image) == original
finally:
    router.rollback()
assert decode.read(image) == original
```

Do not cache a direct import of the replaced callable before activation.
Use the module attribute. One process, quiescent switches and trusted
cooperating writers are required. The included native binary is specific to
the recorded OS and architecture. Rebuild and retest from the source study
on a new host. No Rust toolchain, model, network connection or MorphProof
installation is required to replay on a compatible host.

## Other workflows

- [QR encoding](../examples/qr/README.md) uses the optional `rust` manifest
  filename and `grid` binding. A supplied Rust module implements each named
  function as `pub fn name(grid: &[u8], n: usize) -> i64`. The Python
  argument is a square list of rows of built-in bools, width 1–4096, with
  optional second int equal to the width. Cells cross as row-major zero or
  one. The port must not mutate the grid. Use `notices` for license files.
- [Array processing](../examples/array/application.json) starts from vectorized
  NumPy. [Streaming telemetry](../examples/telemetry/application.json) uses a
  registry of independent channel objects. Each directory has a probe and
  challenge workload. The [language and state contract](regions.md) defines
  supported syntax and exclusions.
- [JavaScript and TypeScript](node.md) have a separate, narrower workflow.
- [The v1 API](../TECHNICAL_GUIDE.md) remains available for the original
  one-argument numerical verification and PyO3 packaging workflow.

### Python API

```python
from morphproof.app import migrate, accept, package

state = migrate("examples/png/application.json", "examples/png/probe.json",
                "runs/api", budget=2)
if state["selected"]:
    review = accept("runs/api", "examples/png/challenge.json", "runs/api-check")
    if review["decision"] == "candidate":
        package("runs/api", "runs/api-check", "runs/api-delivery")
```
