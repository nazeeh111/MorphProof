"""Replay the pinned recording with a type-sensitive codec independent of both ports."""

from __future__ import annotations

import argparse
from collections import Counter
import colorsys
import hashlib
import json
from pathlib import Path
import sys
import time


def decode(v):
    if isinstance(v, list):
        return [decode(item) for item in v]
    if type(v) is dict:
        if set(v) == {"$num"}:
            return {
                "-0": -0.0,
                "NaN": float("nan"),
                "Infinity": float("inf"),
                "-Infinity": -float("inf"),
            }[v["$num"]]
        if set(v) == {"$tuple"}:
            return tuple(decode(v["$tuple"]))
        if set(v) == {"$float"}:
            return float(v["$float"])
        if set(v) == {"$int"}:
            return int(v["$int"])
        raise ValueError("Unsupported marker")
    return v


def normalized(x):
    if type(x) is tuple:
        return ["tuple", [normalized(k) for k in x]]
    if type(x) is float:
        return ["float", x.hex()]
    if type(x) is int:
        return ["int", x]
    raise ValueError(f"Unobservable type {type(x).__name__}")


def replay(directory, native=False):
    file = Path(directory) / "cases.jsonl"
    result = dict(
        sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
        python=sys.version.split()[0],
    )
    module = colorsys
    if native:
        sys.path.insert(0, str(file.parent / "python"))
        import colorsys_pkg_rs

        module = colorsys_pkg_rs
        result["binary_sha256"] = hashlib.sha256(
            Path(module._native.__file__).read_bytes()
        ).hexdigest()
    result.update(subject=module.__name__)
    counts = Counter()
    failures = []
    observations = []
    elapsed = 0
    errors_ns = 0
    for i, line in enumerate(file.read_text().splitlines(), 1):
        row = json.loads(line)
        name = row["fn"]
        if name not in colorsys.__all__:
            raise ValueError("Unexpected colorsys export")
        args = decode(row["args"])
        if set(row) == {"fn", "args", "error"}:
            kind, message = row["error"].split(": ", 1)
            expected = ["raised", kind, message]
        elif set(row) == {"fn", "args", "ok"}:
            expected = normalized(decode(row["ok"]))
        else:
            raise ValueError(f"Unexpected recording format at {i}: {list(row)}")
        fn = getattr(module, name)
        start = time.perf_counter_ns()
        try:
            got = fn(*args)
        except Exception as exc:
            errors_ns += time.perf_counter_ns() - start
            got = ["raised", type(exc).__name__, str(exc)]
            counts["exceptions"] += 1
        else:
            elapsed += time.perf_counter_ns() - start
            got = normalized(got)
        counts[name] += 1
        observations.append(got)
        if got != expected:
            failures.append(dict(line=i, name=name, observed=got, expected=expected))
    result.update(
        counts=counts,
        calls=len(observations),
        mismatches=len(failures),
        failures=failures,
        observation_sha256=hashlib.sha256(
            json.dumps(observations).encode()
        ).hexdigest(),
        successful_call_ns=elapsed,
        exception_ns=errors_ns,
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--native", action="store_true")
    args = p.parse_args()
    print(json.dumps(replay(args.directory, args.native), indent=2))
