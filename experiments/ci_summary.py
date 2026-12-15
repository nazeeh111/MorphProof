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
    classes = sorted(
        {
            event["target"]
            for side in switches
            for row in side.get("receivers_by_call", [])
            for event in row
        }
    )

    def receivers(side):
        def token(x):
            return ids.setdefault(x, len(ids))

        return [
            [
                [
                    classes.index(e["target"]),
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
        receiver_classes=classes,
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


def panel_notices(dev, choices, fresh, other, targets, total_ns):
    """Use one notice per bounded table, keeping the downloadable ledgers separate."""
    meta = development(dev)
    trials = meta.pop("development")
    rows = []
    table = {}
    for key, trial in trials.items():
        if table and len(compact({**table, key: trial})) > 3600:
            rows.append(compact(dict(attempts=table, first=len(rows))))
            table = {}
        table[key] = trial
    if table:
        rows.append(compact(dict(attempts=table, first=len(rows))))

    for key, value in fresh.items():
        plan = dev["trials"][key]["plan"]
        entry = measurements(value)
        # Same order of columns as the development trials table.
        entry["pairs"] = samples(value)
        # Full frame names are in the raw ledgers. Keep a small self-time
        # ranking here alongside the aggregate bridge counts.
        frames = value.get("still_python", {})
        entry["frame_count"] = len(frames)
        entry["remaining"] = {
            k: frames[k]["calls"]
            for k in sorted(frames, key=lambda k: -frames[k]["self_ns"])[:8]
        }
        entry["trace"] = paths(value, plan, targets)
        record = dict(
            plan=key, status=value["status"], deploy=value["deploy"], fresh=entry
        )
        if len(compact(record)) > 3900:
            rows.append(compact(dict(route_for=key, trace=entry.pop("trace"))))
        rows.append(compact(record))
    alt_record = dict(alternative=other["status"], fresh=measurements(other))
    if "direct" in other:
        match = other["direct"]
        alt_record["direct"] = dict(
            plan=choices["joint"],
            status=match["status"],
            roles=match["roles"],
            summary=match.get("summary"),
            pairs=match["pairs"],
            advice=match["advice"],
            violations=match.get("violations"),
            wall_ns=match["wall_ns"],
            native=next((r["abi"] for r in match["executions"] if r.get("abi")), {}),
        )
    rows.append(compact(alt_record))
    costs = {
        strategy: dict(
            ids=[step["attempt"] for step in curve],
            charge_ns=curve[-1]["cost_ns"] if curve else dev["preparation_ns"],
        )
        for strategy, curve in dev["strategies"].items()
    }
    setup = dict(
        plans={k: dev["trials"][k]["plan"] for k in fresh},
        elapsed_ns=total_ns,
        compile_ns=dev["build"]["elapsed_ns"] if dev.get("build") else None,
        environment=dev["environment"],
    )
    rows.append(
        compact(
            dict(
                columns=[
                    "original_ns",
                    "candidate_ns",
                    "original_cpu_ns",
                    "candidate_cpu_ns",
                ],
                panel=meta,
                selections=choices,
                costs=costs,
                setup=setup,
            )
        )
    )
    if len(rows) > 10 or any(len(r) > 4000 for r in rows):
        raise ValueError("Panel summary exceeds check limits. See the full artifact.")
    return rows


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
        targets = load(root / "candidate/regions.json")["targets"]
        return panel_notices(
            dev,
            strategies,
            data["fresh"],
            data["alternative"],
            targets,
            data["total_physical_ns"],
        )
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
    pillow = load(root / "pillow/comparison.json")
    node = load(root / "node-comparison.json")
    cascade = load(root / "node-cascade/result.json")
    return [
        compact(
            dict(
                pillow_vs_selection=pillow["advice"],
                roles=pillow["roles"],
                status=pillow["status"],
                summary=pillow["summary"],
                pairs=pillow["pairs"],
            )
        ),
        compact(
            dict(
                cascade=cascade["decision"],
                summary=cascade["summary"],
                pairs=cascade["pairs"],
                rollback=cascade["rollback"],
                original_exports=cascade["original_exports"],
            )
        ),
        compact(
            dict(
                node_trial=node["comparisons"],
                node=node["engine"],
                compile_ns=node["compile_ns"],
                samples=[
                    {
                        k: [
                            v["elapsed_ns"],
                            v["cpu_ns"],
                            v["worker_ns"],
                            v["rss_bytes"],
                            v["abi"],
                        ]
                        for k, v in row.items()
                    }
                    for row in node["rounds"]
                ],
                passes=node["rounds"][0]["map"]["passes"],
            )
        ),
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
