"""Measure trusted applications in fresh workers with a pinned, explicit source set."""

from __future__ import annotations

import json
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns

from .profile import cuts
from .spec import application, canonical, cases, digest, loads, save


def run(manifest, files, rows, mode="observe", **options):
    start = perf_counter_ns()
    with tempfile.TemporaryDirectory(prefix="morphproof-") as d:
        root = Path(d).resolve() / "code"
        work = root.parent / "work"
        work.mkdir()
        for name, data in files.items():
            dst = root / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        request = dict(
            root=str(root), rows=rows, manifest=manifest, mode=mode, **options
        )
        # Use the active engine even from an editable installation. -I ignores
        # PYTHONPATH, the user's site packages and cwd.
        launcher = (
            "import sys;sys.path.insert(0,sys.argv[1]);"
            "from morphproof.app.worker import main;main()"
        )
        try:
            child = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    launcher,
                    str(Path(__file__).resolve().parents[2]),
                ],
                cwd=work,
                input=canonical(request),
                capture_output=True,
                check=False,
                timeout=90,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"{mode} worker timeout") from exc
        if child.returncode or child.stderr:
            raise RuntimeError(
                f"{mode} worker failed ({child.returncode})\n"
                + child.stderr[-3000:].decode(errors="replace")
            )
        result = loads(child.stdout)
        if not isinstance(result, dict):
            raise ValueError("Invalid worker response")
        final_tree = []
        for path in sorted(work.rglob("*")):
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError("Unsupported effect after the final call")
            final_tree.append(
                [
                    path.relative_to(work).as_posix(),
                    digest(path.read_bytes()) if path.is_file() else None,
                ]
            )
        if final_tree != result["observations"][-1]["effects"]["files"]:
            raise ValueError(
                "Output changed after the final call. Flush or close local files before returning."
            )
        result["wire_bytes"] = len(canonical(request)) + len(child.stdout)
    result["wall_ns"] = perf_counter_ns() - start
    return result


def validate_reference(rows, observations):
    if len(rows) != len(observations):
        raise ValueError("Incomplete reference")
    successes = set()
    for row, obs in zip(rows, observations):
        if row["id"] != obs["id"] or obs.get("raises") != row.get("raises"):
            raise ValueError(
                f"{row['id']}: unexpected reference outcome {obs.get('raises')}"
            )
        if obs.get("returns") is True:
            successes.add(obs["input_sha256"])
    if len(successes) < 2:
        raise ValueError("Need at least two distinct successful inputs")
    return len(successes)


def collect(manifest, files, rows):
    reference = run(manifest, files, rows)
    n = validate_reference(rows, reference["observations"])
    graph = run(manifest, files, rows, "profile")
    memory = run(manifest, files, rows, "memory")
    for other in [graph, memory]:
        if canonical(reference["observations"]) != canonical(other["observations"]):
            raise ValueError(
                "Reference drift across fresh workers. Check nondeterminism and effects."
            )
    for name, node in graph["graph"]["nodes"].items():
        node["positive_delta_bytes"] = (
            memory["graph"]["nodes"].get(name, {}).get("positive_delta_bytes", 0)
        )
    return {
        "observations": reference["observations"],
        "distinct_returns": n,
        "application_ns": reference["elapsed_ns"],
        "graph": graph["graph"],
        "traced_peak_bytes": memory["traced_peak_bytes"],
        "regions": cuts(graph["graph"]),
        "measurements": [
            {"mode": mode, "wall_ns": r["wall_ns"], "wire_bytes": r["wire_bytes"]}
            for mode, r in zip(
                ("observe", "profile", "memory"), [reference, graph, memory]
            )
        ],
    }


def survey(application_path, workload, output):
    """Run three independent passes and rank connected parts of the observed graph."""
    start = perf_counter_ns()
    manifest, files, key = application(application_path)
    rows = cases(workload)
    destination = Path(output)
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Choose a fresh survey directory")
    result = collect(manifest, files, rows)
    if application(application_path)[2] != key or canonical(rows) != canonical(
        cases(workload)
    ):
        raise ValueError("Application or workload changed during profiling")
    result.update(
        schema="morphproof/survey@1",
        application_sha256=key,
        workload_sha256=digest(canonical(rows)),
        python=platform.python_version(),
        elapsed_ns=perf_counter_ns() - start,
    )
    destination.mkdir(exist_ok=True, parents=True)
    save(destination / "survey.json", result)
    return result


def configure(commands):
    sub = commands.add_parser(
        "survey", help="Profile a trusted application and rank connected regions"
    )
    sub.add_argument("application", type=Path, help="Application manifest")
    sub.add_argument("--workload", type=Path, required=True)
    sub.add_argument("-o", "--output", type=Path, required=True)

    def execute(args):
        result = survey(args.application, args.workload, args.output)
        print(
            json.dumps(
                {
                    "report": str(args.output / "survey.json"),
                    "distinct_returns": result["distinct_returns"],
                    "regions": result["regions"][:5],
                },
                indent=2,
            )
        )
        return 0

    sub.set_defaults(execute=execute)
