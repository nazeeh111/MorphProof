"""One fixed-boundary coding-agent exercise. See protocol.md for the prospective design."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import importlib
from pathlib import Path
import random
import shutil
import sys
from time import perf_counter_ns


from morphproof.app.bindings import Router
from morphproof.app.build import compile_source
from morphproof.app.challenge import Challenge, difference, route_check
from morphproof.app.lower import emit
from morphproof.app.spec import application, cases, digest, loads, save
from morphproof.app.study import method
from morphproof.app.survey import collect, run
from panel import alternative, environment, rollback


ARMS = ("direct", "rust-anything", "morphproof")
PNG = Path(__file__).resolve().parents[1] / "examples" / "png"
BRIEF = """# Fixed-boundary exercise

Implement the four scanline filters in solution.rs. Use Rust 2021, stable
standard library, safe code and no external dependencies. Match the source
in project/png.py. The Python binding calls each of your functions with
stride, a mutable row and a distinct read-only previous row. You receive
the same nonempty length (at most 2^31), and stride in 1..65535. The
input scanline and result are the same object. Replace each row in place.
The entry point, binding and selection are fixed for all arms. Optimize the
complete application. Only the contents of solution.rs will be submitted.
Do not change the signatures. Keep helper functions private.

The common command 'python check.py' builds and differentially checks your
current submission against the two application probes, up to twice. The
reference and initial workload are in project/. No network or access to
other exercises or evaluation data. You may inspect your own working
directory and run local analyses. Do not access the comparison harness or
its engine, other workspaces or the hidden workload. You may inspect the
driver output and the files in your own assigned folder. No additional
native builds. Use only the assigned migration tool, if any.

Report attempts, human help, exact tool command count, difficulties and
anything you did not check. The same time and command caps apply across
arms. No git commands or pushes. The evaluator tests fresh inputs after
all submissions have been fixed.
"""


def setup(work):
    manifest, files, _ = application(PNG / "application.json")
    for arm in ARMS:
        path = work / arm
        project = path / "project"
        project.mkdir(parents=True)
        for name in ["png.py", "decode.py", "application.json", "probe.json", "run.py"]:
            shutil.copyfile(PNG / name, project / name)
        (path / "TASK.md").write_text(BRIEF)
        (path / "solution.rs").write_text(
            "\n".join(
                f"pub fn {k.split(':')[1]}(stride: i64, row: &mut [u8], previous: &[u8]) {{\n    todo!()\n}}\n"
                for k in manifest["regions"]
            )
        )
        (path / "check.py").write_text(
            "import runpy,sys\nfrom pathlib import Path\n"
            f"sys.path.insert(0,{str(Path(__file__).resolve().parent)!r})\n"
            "from agent_trial import practice\npractice(Path(__file__).resolve().parent)\n"
        )
    if len(files) != 2:
        raise ValueError("Unexpected application definition")


def build(dest, m, f, submitted):
    targets, declined = emit(dest, m, f)
    if declined or len(targets) != 4:
        raise ValueError("Expected four byte filters")
    path = dest / "port.rs"
    code = path.read_text()
    # Leave exactly the common ABI. The generated algorithms are removed
    # before compiling an agent submission.
    for key, target in targets.items():
        symbol = target["symbol"] + "_row"
        start = code.index("fn " + symbol + "(")
        end = code.index("/// # Safety", start)
        fn = key.split(":")[1]
        code = (
            code[:start]
            + f"""fn {symbol}(step: i64, row: &mut [u8], prev: &[u8]) {{
    submitted::{fn}(step, row, prev)
}}

"""
            + code[end:]
        )
    code += (
        "\nmod submitted {\n#![forbid(unsafe_code)]\n"
        + submitted.decode("utf-8")
        + "\n}\n"
    )
    path.write_text(code)
    receipt = compile_source(dest)
    return targets, receipt


def plan(targets):
    return dict(members=sorted(targets), transfer="borrow", batch=0, state="none")


def practice(directory):
    start = perf_counter_ns()
    log = directory / "practice.json"
    attempts = loads(log.read_bytes()) if log.exists() else []
    if len(attempts) >= 2:
        raise ValueError("Development build limit reached")
    src = (directory / "solution.rs").read_bytes()
    attempt = dict(submitted=digest(src), status="incomplete")
    attempts.append(attempt)
    save(log, attempts)
    project = directory / "project"
    try:
        m, f, _ = application(project / "application.json")
        rows = cases(project / "probe.json")
        stage = directory / f"build-{len(attempts)}"
        targets, receipt = build(stage, m, f, src)
        attempt["compile_ns"] = receipt["elapsed_ns"]
        check = run(m, f, rows)
        profile = run(m, f, rows, "profile")
        trial = run(
            m, f, rows, "profile", plan=plan(targets), candidate=str(stage.resolve())
        )
        route_check(targets, profile["graph"], plan(targets), trial)
        diff = difference(check["observations"], trial["observations"])
        attempt.update(
            status="incompatible" if diff else "compatible",
            mismatch=diff,
            abi=trial["abi"],
        )
    except Exception as exc:
        attempt.update(status="failed", error=str(exc)[:2400])
    finally:
        attempt["elapsed_ns"] = perf_counter_ns() - start
        save(log, attempts)
        print(attempt)


def freeze(work, out):
    out.mkdir(parents=True, exist_ok=False)
    records = {}
    for arm in ARMS:
        path = work / arm
        solution = path / "solution.rs"
        if not solution.exists():
            records[arm] = dict(status="absent")
            continue
        data = solution.read_bytes()
        (out / (arm + ".rs")).write_bytes(data)
        log = path / "practice.json"
        records[arm] = dict(
            submitted=digest(data),
            attempts=loads(log.read_bytes()) if log.exists() else [],
        )
    save(out / "submissions.json", records)


@contextmanager
def local_imports():
    sys.path.insert(0, str(PNG))
    try:
        yield
    finally:
        sys.path.pop(0)
        sys.modules.pop("png", None)
        sys.modules.pop("images", None)


def fixtures(seed):
    rng = random.Random(int(seed[:16], 16))
    with local_imports():
        images = importlib.import_module("images")
        rows = [
            images.case(w, h, [rng.randrange(5) for _ in range(h)], rng.randrange(256))
            for w, h in [(2, 7), (16, 32), (97, 31), (321, 80), (513, 171)]
        ]
    return rows, [
        (stride, rng.randbytes(n), rng.randbytes(n))
        for stride in [1, 3, 4]
        for n in [1, 3, 9, 31, 257]
        for _ in range(4)
    ]


def components(directory, targets, probes):
    with local_imports():
        mod = importlib.import_module("png")
        pairs = []
        for key in targets:
            function = getattr(mod, key.split(":")[1])
            for step, current, previous in probes:
                row = bytearray(current)
                function(step, row, previous, row)
                pairs.append((function.__name__, step, current, previous, bytes(row)))
        failures = []
        with Router(directory, plan(targets)):
            for name, step, current, previous, expected in pairs:
                row = bytearray(current)
                prior = bytearray(previous)
                try:
                    ret = getattr(mod, name)(step, row, prior, row)
                    if ret is not None or row != expected or prior != previous:
                        raise ValueError(f"Expected {expected.hex()}, got {row.hex()}")
                except Exception as exc:
                    failures.append(
                        dict(
                            filter=name,
                            stride=step,
                            row=current.hex(),
                            previous=previous.hex(),
                            error=str(exc),
                        )
                    )
    return dict(checked=len(pairs), failures=failures)


def evaluate(out, seed):
    records = loads((out / "submissions.json").read_bytes())
    for arm, record in records.items():
        if "submitted" in record and record["submitted"] != digest(
            (out / (arm + ".rs")).read_bytes()
        ):
            raise ValueError("Changed submission")
    if (out / "evaluation.json").exists():
        raise ValueError("Keep the first panel")
    m, f, key = application(PNG / "application.json")
    result = dict(
        environment=environment(),
        freeze=seed,
        application=key,
        method=method(),
        arms={},
    )
    save(out / "evaluation.json", result)
    rows, probes = fixtures(seed)
    save(out / "workload.json", rows)
    development = cases(PNG / "probe.json")
    train = collect(m, f, development)
    fresh = collect(m, f, rows)
    save(out / "development-profile.json", train)
    save(out / "fresh-profile.json", fresh)
    for arm in ARMS:
        start = perf_counter_ns()
        record = records[arm]
        trial = result["arms"][arm] = dict(status="incomplete", deploy=False)
        if "submitted" not in record:
            continue
        dest = out / (arm + "-build")
        try:
            targets, meta = build(dest, m, f, (out / (arm + ".rs")).read_bytes())
            trial.update(build=meta, components=components(dest, targets, probes))
            choice = plan(targets)
            for phase, workload, survey in (
                ("development", development, train),
                ("fresh", rows, fresh),
            ):
                tester = Challenge(m, f, workload, survey, dest, targets)
                trial[phase] = tester.test(choice, shrink=False)
            valid = all(
                trial[p]["status"] == "compatible" for p in ("development", "fresh")
            )
            if valid:
                valid = (
                    rollback(tester, choice, trial["fresh"])
                    and not trial["components"]["failures"]
                )
            trial["status"] = "compatible" if valid else "failed"
            trial["deploy"] = valid and all(
                trial[p]["summary"]["useful"] for p in ("development", "fresh")
            )
        except Exception as exc:
            trial.update(error=str(exc), status="error")
        trial["elapsed_ns"] = perf_counter_ns() - start
        print(arm, trial["status"], trial["deploy"], flush=True)
        save(out / "evaluation.json", result)
    result["alternative"] = alternative("png", m, f, rows, fresh)
    save(out / "evaluation.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="operation", required=True)
    init = subs.add_parser("setup")
    init.add_argument("work", type=Path)
    seal = subs.add_parser("freeze")
    seal.add_argument("work", type=Path)
    seal.add_argument("out", type=Path)
    check = subs.add_parser("evaluate")
    check.add_argument("out", type=Path)
    check.add_argument("--revision", required=True)
    args = parser.parse_args()
    if args.operation == "setup":
        setup(args.work)
    elif args.operation == "freeze":
        freeze(args.work, args.out)
    else:
        evaluate(args.out, args.revision)
