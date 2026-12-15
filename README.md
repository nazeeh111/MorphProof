# MorphProof

**Move a measured part of a Python application to Rust while keeping its public API.**

Give MorphProof a source manifest and representative calls. It records the
original behavior, profiles connected functions, generates Rust for supported
regions and times alternative boundaries through the application entry point.
The original stays active until you explicitly switch. A working Rust port
can still lose to Python or NumPy.

[Run a migration](docs/quickstart.md) · [Language and state contract](docs/regions.md) · [Measured results](experiments/results-v2/README.md) · [Reproduce](experiments/README.md) · [Agent integrations](docs/integrations.md) · [Review findings](docs/verification/application-review.md)

On [four previously unused scientific images](experiments/results-v2/scientific.md),
the generated Rust filters sped up PyPNG by **13.15×** after initialization.
**Pillow was 1.30× faster** than the hybrid at the same API boundary. On
[ten palette images](experiments/results-v2/external-darwin/README.md),
none of those filters ran. MorphProof kept the original decoder.

On the [first development panel](experiments/results-v2/README.md), all
four filters together reached 17.03× and a fused NumPy pipeline reached
5.73×. The original meter search kept Python. Neither of the
[two prospective source selections](experiments/results-v2/holdout/README.md)
deployed. [Direct comparisons](experiments/results-v2/direct.md) favored
SciPy for mixed telemetry and a simple indexed loop for the Node sensor.

Start your own [repository draft](docs/applications.md#starting-from-a-repository)
with `morphproof init path/to/src --entry myapp.api:run -o runs/draft`.
Review the discovered imports and language contract before running trusted code.

## Decode a PNG through both implementations

Use Python 3.10+, a native linker and Rust. Run trusted code only.
The workers execute staged application files with disposable local effects.
They are not a sandbox.

```sh
python -m pip install -e .
morphproof migrate examples/png/application.json --workload examples/png/probe.json --plans 2 -o runs/png
morphproof workbench runs/png
```

Open `runs/png/workbench.html` to compare partitions, inspect calls still
running in Python or edit a candidate. If the decision is `candidate`, try
the second workload and test state transfer. If the decision is `original`,
keep the current implementation.

```sh
morphproof accept runs/png --workload examples/png/challenge.json -o runs/png-check
morphproof workbench runs/png --evaluation runs/png-check
```

For an existing library alternative, [compare the two implementations
directly](docs/quickstart.md#compare-a-library-alternative-before-accepting)
on your development workload. This is useful when a vectorized library
may already remove the bottleneck.

Only after a fresh `candidate` decision can you export the checked build.
The package includes source, its platform-specific library, an opt-in
binding, the application and an offline replay. It needs no coding agent.

```sh
morphproof package runs/png --evaluation runs/png-check -o runs/delivery
python -I runs/delivery/recheck.py
```

| Application | What moves | What stays |
| --- | --- | --- |
| [PyPNG](examples/png) | Generated ordered byte filters with copy or borrow | Chunk parsing, zlib and row assembly |
| [QR encoding](examples/qr) | Handwritten scoring kernels with generated grid bindings | Data selection, error correction and mask search |
| [NumPy](examples/array) | Elementwise maps, separate or fused | NumPy reduction and report |
| [Telemetry](examples/telemetry) | Float maps and bounded per-object updates | Channel registry and replies |
| [Integer fold](examples/subarray) | Bounded list reductions in signed 64-bit arithmetic | Input validation and packing |
| [Node](docs/node.md) | Up to eight fused Float64Array maps through Node-API | Scalar exports and rollback |

The [application contract](docs/applications.md) tracks binary64 behavior,
exceptions, mutation, ordered containers, aliases and declared effects.
Finite comparisons and [specific bounded enumerations](docs/verification/application-review.md)
leave other inputs unverified. These workflows do not translate arbitrary repositories.

## The original numerical workflow

A deliberately seeded Rust loop skips its first item. On the recorded input `[1.0]`, Python returns **1.0** and the Rust candidate returns **0.0**. Restoring the generated loop passes 64 fresh positional comparisons and 3 keyword checks. Those finite checks leave other inputs untested.

[Replay a repair](#replay-a-repair) · [Inspect the recorded case](docs/presentation/README.md) · [Download the complete worked-example ZIP](https://raw.githubusercontent.com/nazeeh111/MorphProof/131f4aee72c32653d849a8f6c2462a522fa86537/docs/presentation/worked-example.zip) · [Run the workflow](#a-small-complete-workflow)

MorphProof compiles supported numerical Python to Rust and compares the reference and candidate in separate processes. Studio opens the recorded disagreement when one is available and lets you select the restored attempt, inspect the source and export either report. The recorded repair restored the generated source deterministically.

<picture>
  <source media="(max-width: 600px)" srcset="docs/current-studio/witness-390.png">
  <img src="docs/current-studio/witness-1280.png" alt="The current MorphProof Studio opens the seeded omission with input [1.0], Python reference 1.0, candidate 0.0, and buttons for the failure and restored attempts.">
</picture>

## Replay a repair

A short counterexample is useful for debugging. A repair that handles only
short lists can still fail the longer inputs. On the [recorded energy case](docs/presentation/README.md),
a candidate that returns zero for lists of length three or more passes all
five saved witnesses and fails **nine** of the original calls.

Try the complete replay from a source checkout with Python 3.10+. The
following comparison uses two trusted Python implementations and the existing
[three-function campaign](examples/demo/README.md). No compiler is needed.

```sh
python -m pip install -e .
morphproof replay examples/kernels.py examples/alternate.py --evidence examples/demo/failed
```

The [alternate implementation](examples/alternate.py) matched all **398**
saved comparisons, including 384 positional calls, 9 keyword calls and 5
minimized examples. The JSON report separates these counts. A mismatch
identifies the call, its input and both fresh outcomes.

Use your own original file and current candidate as the two module paths.
Replay reads the prior campaign as data and starts each explicitly supplied
module in its own process. **Run trusted code only.** Keep the six
[evidence files](docs/contracts.md#replay-a-campaign) together. After a
successful replay, run a fresh `verify` campaign to exercise new inputs.

## A small, complete workflow

Use Python 3.10+. Native compilation also needs Rust 1.99.1 and a native linker; generated crates pin PyO3 0.27.2. First compilation downloads open-source crates. No model or API key is required.

```sh
git clone https://github.com/nazeeh111/MorphProof.git
cd MorphProof
python -m venv .venv
source .venv/bin/activate             # Windows: .venv\Scripts\activate
python -m pip install -e .
morphproof transform examples/kernels.py --contract examples/contract.json -o runs/native
morphproof studio runs/native/evidence --serve
```

Open the printed loopback URL. Choose a fresh output directory for each run. Exit `0` means compatible on sampled inputs, `1` means a mismatch or incomplete verification, and `2` means invalid input or a build failure.

Native builds resolve the Cargo lockfile before locked compilation, use an owned target directory, and select the library reported by Cargo. Builds of the same candidate cannot run simultaneously. For caught build or publication failures, MorphProof attempts to preserve the previous native file and invalidates its build receipt; retry after correcting the failure. If native restoration fails, the error names the retained backup. Input changes during compilation cause a refusal. These checks assume cooperating local writers; they do not cover power loss or hostile filesystem changes.

For a recorded example without compilation, extract the worked artifact and open `repaired/studio.html`. Its native replay requires macOS ARM64 and Python 3.12. The archived browser viewer is portable. To render the same reports with the current Studio, run `morphproof studio repaired` from the extracted directory. The original native case used Rust 1.100.0, distinct from the repository's unchanged 1.99.1 pin.

## What the original compiler supports

- Pure, deterministic functions with one `list[float]` parameter and a float result.
- Ordered loops, float accumulators, constant slices/indexes, arithmetic, comparisons, `if`, `len`, `abs` and supported literal exceptions. Unsupported syntax is rejected.
- Declared import and keyword names, binary64 operation order, exception type/message, signed zero, infinity and NaN class. Exact comparison is the default.

[The contract specification](docs/contracts.md) defines the domain and budgets. NumPy objects, stateful code, arbitrary repositories and universal equivalence are outside the original compiler's claims. Execute trusted source only: worker separation is **not a security sandbox**.

## Inspect, challenge, repair, deliver

```sh
morphproof inspect path/to/repository -o inventory.json
morphproof discover path/to/kernel.py -o contract.json
morphproof verify original.py candidate.py --contract contract.json -o runs/check
```

Review discovered contracts before use. Campaigns retain snapshots, hashes, tested observations, minimized counterexamples and replay scripts. Studio switches between recorded attempts and Python/Rust source, filters functions and exports the selected report.

![Actual Studio showing the seeded native failure and minimized witness](docs/current-studio/studio-desktop.png)

## Development and evidence

```sh
python -m pip install -e '.[test]'
python -m pytest -q
```

Studio supports keyboard attempt selection, source tabs and report downloads. [Current failure and restored captures](docs/current-studio/CAPTURES.md) come from the original recorded reports. [Verification and limits](docs/current-studio/VERIFICATION.md) distinguish current checks, recorded native replay and fresh native compilation.

<a id="the-actual-demonstration"></a>
<a id="adaptive-testing-measured-experimental"></a>
<a id="python-api"></a>
The [complete guide](TECHNICAL_GUIDE.md) preserves the Python API, package delivery commands, historical three-function repair and measured selector study. That study does **not** establish an adaptive advantage; boundary testing remains the default. Historical benchmark results are not new performance measurements.

[Technical report](docs/technical-report.md) · [Research](docs/research.md) · [Agent integrations](docs/integrations.md) · [Original release](https://github.com/nazeeh111/MorphProof/releases/latest) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE) · [Third-party notices](docs/THIRD_PARTY.md)
