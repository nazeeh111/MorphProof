"""Publish a small, readable check summary in addition to the downloadable raw artifacts."""

import json
from pathlib import Path
import sys


def load(path):
    return json.loads(path.read_bytes())


def measurements(trial):
    """Only public benchmark metrics. Never print worker messages in CI notices."""
    keys = ["original", "candidate"]
    metrics = trial.get("metrics", {})
    return dict(
        summary=trial.get("summary"),
        pairs=trial.get("pairs", []),
        metrics={k: metrics[k] for k in keys if k in metrics},
        regressions=[
            row["id"] for row in metrics.get("calls", []) if row["speedup"] < 1
        ],
        rollback=trial.get("rollback"),
        abi=next((r["abi"] for r in trial.get("executions", []) if r.get("abi")), {}),
        routes=trial.get("routes"),
        remaining={k: v["calls"] for k, v in trial.get("still_python", {}).items()},
        wall_ns=trial.get("wall_ns"),
    )


def compact(obj):
    return json.dumps(obj, separators=(",", ":"), allow_nan=False)


def render(root, title):
    if title == "agents":
        data = load(root / "evaluation.json")
        if (
            data["method"]
            != "e8c67b48d27eb24eaef240c2b92431dae09e14eecde3d539ad928d7407dbb11d"
        ):
            raise ValueError("Unexpected engine revision")
        if set(data["arms"]) != {"direct", "morphproof", "rust-anything"}:
            raise ValueError("Incomplete replay")
        rows = [compact(data["environment"])]
        for key, trial in data["arms"].items():
            rows.append(
                compact(
                    dict(
                        arm=key,
                        status=trial["status"],
                        deploy=trial["deploy"],
                        checked=trial.get("components", {}).get("checked"),
                        failed=len(trial.get("components", {}).get("failures", [])),
                        build_ns=trial.get("build", {}).get("elapsed_ns"),
                        elapsed_ns=trial.get("elapsed_ns"),
                        development=trial.get("development", {}).get("summary"),
                        fresh=measurements(trial.get("fresh", {})),
                    )
                )
            )
        alt = data["alternative"]
        rows.append(
            compact(dict(arm="Pillow", status=alt["status"], fresh=measurements(alt)))
        )
        return rows

    if title.startswith("panel-"):
        data = load(root / "evaluation.json")
        strategies = load(root / "freeze.json")["selections"]
        dev = load(root / "development.json")
        rows = [f"{len(dev['trials'])} physical trials / {dev['plans']} proposed"]
        for key, value in data["fresh"].items():
            rows.append(
                compact(
                    dict(
                        plan=key,
                        status=value["status"],
                        deploy=value["deploy"],
                        fresh=measurements(value),
                    )
                )
            )
        alt = data["alternative"]
        rows.append(compact(dict(alternative=alt["status"], fresh=measurements(alt))))
        rows.append(compact(strategies))
        rows.append(
            compact(
                {
                    strategy: dict(
                        ids=[step["attempt"] for step in curve],
                        charge_ns=curve[-1]["cost_ns"]
                        if curve
                        else dev["preparation_ns"],
                    )
                    for strategy, curve in dev["strategies"].items()
                }
            )
        )
        rows.append(
            compact(
                dict(
                    plans={key: dev["trials"][key]["plan"] for key in data["fresh"]},
                    elapsed_ns=data["total_physical_ns"],
                    compile_ns=dev["build"]["elapsed_ns"] if dev.get("build") else None,
                    environment=dev["environment"],
                )
            )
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
        escaped = line.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::notice title={name}::{escaped}")
