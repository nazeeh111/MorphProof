"""Apply an installed py2many CLI without treating Rust text as an application migration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
from time import perf_counter_ns


def run(args, cwd):
    start = perf_counter_ns()
    try:
        proc = subprocess.run(
            args, cwd=cwd, capture_output=True, text=True, timeout=120, check=False
        )
        info = dict(
            exit_code=proc.returncode,
            stdout=proc.stdout[-3000:],
            stderr=proc.stderr[-3000:],
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        info = dict(error=str(exc))
    return dict(command=args, elapsed_ns=perf_counter_ns() - start, **info)


def attempt(source, out):
    out.mkdir(parents=True)
    shutil.copyfile(source, out / source.name)
    info = {"source": str(source)}
    info["translation"] = run(["py2many", "--rust", source.name], out)
    rust = out / source.with_suffix(".rs").name
    if rust.is_file():
        info["compilation"] = run(
            ["rustc", "--edition=2021", "--crate-type=lib", rust.name], out
        )
    info["classification"] = "unverified"
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    results = [
        attempt(src, args.output / f"case-{i}") for i, src in enumerate(args.files)
    ]
    (args.output / "py2many.json").write_text(json.dumps(results, indent=2) + "\n")
