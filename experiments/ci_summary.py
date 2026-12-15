"""Publish a small, readable check summary in addition to the downloadable raw artifacts."""

import json
from pathlib import Path
import sys


def load(path):
    return json.loads(path.read_bytes())


def render(root, title):
    if title.startswith("panel-"):
        data = load(root / "evaluation.json")
        strategies = load(root / "freeze.json")["selections"]
        dev = load(root / "development.json")
        rows = [f"{len(dev['trials'])} physical trials / {dev['plans']} proposed"]
        for key, value in data["fresh"].items():
            score = value.get("summary", {})
            rows.append(
                f"{key} {value['status']}, deploy={value['deploy']}, "
                f"wall={score.get('speedup')}, CPU={score.get('cpu_speedup')}"
            )
        alt = data["alternative"]
        rows.append(f"native alternative {alt['status']} {alt.get('summary', {})}")
        rows.extend(
            f"{strategy} {key or 'keep'}" for strategy, key in strategies.items()
        )
        return rows
    if title == "comparisons":
        return [
            f"{side} {x['calls']} calls, {x['mismatches']} mismatches, "
            f"{x['counts']['exceptions']} exceptions"
            for side in ("python", "port")
            for x in [load(root / f"{side}.json")]
        ]
    if title == "py2many":
        return [
            f"{r['source']} translation exit {r['translation'].get('exit_code')}, "
            f"standalone rustc exit {r.get('compilation', {}).get('exit_code')}"
            for r in load(root / "py2many.json")
        ]
    replay = load(root / "replay.json")
    fresh = load(root / "evaluation/acceptance.json")
    return [
        f"Replay {replay['status']} ({replay['cases']} cases, {replay['sequence_calls']} switch calls)",
        f"PNG {fresh['decision']} {fresh['summary']}",
        *[
            f"{ext} {load(root / ('node-' + ext) / 'result.json')['decision']}"
            for ext in ("mjs", "mts")
        ],
    ]


if __name__ == "__main__":
    base, name = sys.argv[1:]
    for line in render(Path(base), name):
        print(f"::notice title={name}::{line}")
