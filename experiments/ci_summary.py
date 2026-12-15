"""Publish a small, readable check summary in addition to the downloadable raw artifacts."""

import json
from pathlib import Path
import sys


def load(path):
    return json.loads(path.read_bytes())


def samples(trial):
    return [
        [
            p["original_ns"],
            p["candidate_ns"],
            p["original_cpu_ns"],
            p["candidate_cpu_ns"],
        ]
        for p in trial.get("pairs", [])
    ]


def development(dev):
    """Publish measurements once per unique plan, in physical trial order."""
    runs = {}
    for key, trial in dev["trials"].items():
        runs[key] = dict(
            plan=trial["plan"],
            status=trial["status"],
            pairs=samples(trial),
            wall_ns=trial["wall_ns"],
            violations=trial.get("violations", []),
        )
    return dict(
        development=runs,
        proposed=dev["plans"],
        preparation_ns=dev["preparation_ns"],
        application_sha256=dev["key"],
        probes_sha256=dev["probes"],
    )


def paths(trial, plan, targets):
    """Compact original counts and measured per-request native and host execution."""
    ledger = trial["executions"]
    switches = [r for r in ledger if r["mode"] == "rollback"]
    if len(switches) != 2 or not all("python_by_request" in r for r in switches):
        return None
    left, right = switches
    members = plan["members"]
    names = [k + ".update" if targets[k]["kind"] == "state" else k for k in members]

    def matrix(side):
        return [
            [row.get(k, {}).get("calls", 0) for k in names]
            for row in side["python_by_request"]
        ]

    def native(side):
        return [[row.get(k, 0) for k in members] for row in side["native_by_call"]]

    original = left["python_by_request"]
    units = []
    for row in original:
        units.append(
            [
                row.get(name, {}).get(
                    f"batch_{plan['batch']}"
                    if plan.get("batch") and targets[key].get("chunkable")
                    else "calls",
                    0,
                )
                for name, key in zip(names, members)
            ]
        )
    # Preserve equality of register values across both traces without repeating
    # long hashes. Tokens identify distinct field-digest values in this run.
    ids = {}

    def receivers(side):
        def token(x):
            return ids.setdefault(x, len(ids))

        return [
            [
                [
                    e["target"],
                    e["identity"],
                    e["native"],
                    token(e["before"]),
                    token(e["after"]),
                ]
                for e in batch
            ]
            for batch in side.get("receivers_by_call", [])
        ]

    single = [
        r
        for r in ledger
        if r["side"] == "candidate" and r["mode"] in ("profile", "memory", "time")
    ]
    return dict(
        names=names,
        logical=matrix(left),
        units=units,
        items=[row[names[0]]["items"] for row in original]
        if "min_native_items" in plan
        else [],
        native=native(right),
        python=matrix(right),
        profiled_python=matrix(single[0]),
        active_native=[native(r) for r in single],
        successful=[
            [row.get(k, 0) for k in members] for row in single[0]["success_by_call"]
        ],
        observations_match=left["observation_sha256"] == right["observation_sha256"],
        original_receivers=receivers(left),
        tested_receivers=receivers(right),
        phases=[step["action"] for step in right["transitions"]],
    )


def measurements(trial):
    """Only public benchmark metrics. Never print worker messages in CI notices."""
    keys = ["original", "candidate"]
    metrics = trial.get("metrics", {})
    return dict(
        summary=trial.get("summary"),
        request_ids=[c["id"] for c in metrics.get("calls", [])],
        request_ns={
            name: [
                r["elapsed_ns"]
                for r in trial.get("executions", [])
                if r["side"] == name and r["mode"] == "time" and "elapsed_ns" in r
            ]
            for name in keys
        },
        pairs=trial.get("pairs", []),
        metrics={k: metrics[k] for k in keys if k in metrics},
        regressions=[
            row["id"] for row in metrics.get("calls", []) if row["speedup"] < 1
        ],
        rollback=trial.get("rollback"),
        abi=next((r["abi"] for r in trial.get("executions", []) if r.get("abi")), {}),
        routes=trial.get("routes"),
        retained_requests=trial.get("retained_requests"),
        violations=trial.get("violations"),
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
        rows = [compact(development(dev))]
        targets = load(root / "candidate/regions.json")["targets"]
        for key, value in data["fresh"].items():
            rows.append(
                compact(
                    dict(
                        plan=key,
                        status=value["status"],
                        deploy=value["deploy"],
                        fresh=dict(
                            measurements(value),
                            trace=paths(value, dev["trials"][key]["plan"], targets),
                        ),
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
    meter = load(root / "meter/study.json")
    mcheck = root / "meter-check/acceptance.json"
    live = root / "meter-live.json"
    return [
        compact(
            dict(
                png_consumer=load(root / "live.json"),
                meter_development=meter["decision"],
                meter_acceptance=load(mcheck)["decision"] if mcheck.exists() else None,
                meter_consumer=load(live) if live.exists() else None,
            )
        ),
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
