"""Recompute the public timing gates and check receipts without importing MorphProof."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from statistics import median

BASE = Path(__file__).resolve().parent / "results-v2"
FROZEN = "5ee7abe76fcfd535175f46464035cea171e61cf7"
METHOD = "e8c67b48d27eb24eaef240c2b92431dae09e14eecde3d539ad928d7407dbb11d"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    return json.loads((BASE / path).read_bytes())


def sha(path):
    return sha256((BASE / path).read_bytes()).hexdigest()


def digest(value):
    return sha256(
        json.dumps(value, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def paired(data):
    pairs = data["pairs"]
    check(len(pairs) == 5, "Need five paired comparisons")
    ratios = []
    for kind in ("_ns", "_cpu_ns"):
        values = [(p["original" + kind], p["candidate" + kind]) for p in pairs]
        check(all(x > 0 and y > 0 for x, y in values), "Invalid duration")
        ratios.append([x / y for x, y in values])
    elapsed, cpu = map(median, ratios)
    wins = sum(r > 1 for r in ratios[0])
    expected = dict(
        speedup=elapsed,
        cpu_speedup=cpu,
        trials=5,
        paired_wins=wins,
        useful=elapsed >= 1.05 and cpu >= 1.05 and wins >= 4,
        original_ns=median(p["original_ns"] for p in pairs),
        candidate_ns=median(p["candidate_ns"] for p in pairs),
    )
    check(data["summary"] == expected, "Paired decision changed")
    return expected


def holdouts():
    for task in ("mean", "subarray"):
        folder = Path("holdout") / task
        result = load(folder / "result.json")
        check(result["method"] == METHOD and result["decision"] == "original", task)
        check(result["sha256"] == sha(folder / "project/subject.py"), task)
        check(result["fresh_sha256"] == digest(load(folder / "fresh.json")), task)
        check(
            load(folder / "selection.json")["study_sha256"]
            == sha(folder / "study/study.json"),
            task,
        )
        check(result["v1"]["exit_code"] == 2, task)
        if task == "mean":
            check(
                result["status"] == "compatible"
                and not paired(result["fresh"])["paired_wins"],
                task,
            )
            check(
                sha(folder / "study/attempt-001/port.rs")
                == load(folder / "study/attempt-001/build.json")["source_sha256"],
                task,
            )
        else:
            check(result["status"] == "unsupported" and result["declined"], task)


def replay(jobs):
    check(load("agents/first/evaluation.json")["freeze"] == FROZEN, "Unexpected freeze")
    check(
        load("agents/first/failure.json")["scored_arms"] == 0,
        "First run must remain incomplete",
    )
    attempts = load("agents/submissions.json")
    check(len(load("agents/workload.json")) == 5, "Missing fresh images")
    for name, info in attempts.items():
        check(info["submitted"] == sha(f"agents/{name}.rs"), name)
        check(
            1 <= len(info["attempts"]) <= 2
            and info["attempts"][-1]["submitted"] == info["submitted"],
            name,
        )
    records = jobs["replay"]["notices"]
    check(records[0]["method"] == METHOD, "Wrong evaluator")
    check(
        set(r["arm"] for r in records[1:]) == set(attempts) | {"Pillow"},
        "Missing comparison",
    )
    for r in records[1:]:
        name, data = r["arm"], r["fresh"]
        result = paired(data)
        if name != "Pillow":
            check(r["checked"] == 240 and not r["failed"], name)
            check(
                r["deploy"]
                and r["status"] == "compatible"
                and r["development"]["useful"]
                and result["useful"],
                name,
            )
            check(
                data["rollback"]["same"]
                and data["rollback"]["active"]
                and sum(data["abi"].values()) == 272,
                name,
            )
        describe(name, data)


def describe(name, data):
    s, m = data["summary"], data["metrics"]
    print(f"{name:19} {s['speedup']:6.2f}x {s['cpu_speedup']:6.2f}x", end=" ")
    for part in ("original", "candidate"):
        point = m[part]
        print(
            f" {s[part + '_ns'] / 1e6:7.3f} ms {point['calls_per_second']:8.1f}/s {point['peak_rss_bytes'] / 2**20:5.1f} MiB",
            end="",
        )
    print("   slower", ", ".join(data["regressions"]) or "none")


def panel(jobs):
    for app in ("png", "qr", "array", "telemetry"):
        notes = jobs[f"regions ({app})"]["notices"]
        trials = {r["plan"]: r for r in notes if isinstance(r, dict) and "plan" in r}
        choices, costs, meta = notes[-3:]
        check(meta["environment"]["method"] == METHOD, app)
        check(set(trials) == set(meta["plans"]) == set(choices.values()) - {None}, app)
        for policy, pid in choices.items():
            charged = costs[policy]
            check(
                len(charged["ids"]) <= 4 and charged["charge_ns"] >= meta["compile_ns"],
                policy,
            )
            check(pid is None or pid in charged["ids"], policy)
        for pid, t in trials.items():
            check(digest(meta["plans"][pid])[:12] == pid, pid)
            data = t["fresh"]
            score = paired(data)
            passed = (
                t["status"] == "compatible"
                and score["useful"]
                and all(v is not False for v in data["rollback"].values())
            )
            check(
                t["deploy"] == passed
                and set(data["abi"]) == set(meta["plans"][pid]["members"]),
                pid,
            )
        joint = choices["joint"]
        if joint:
            describe(app, trials[joint]["fresh"])
        else:
            print(app, "kept original")
        other = next(r for r in notes if isinstance(r, dict) and "alternative" in r)
        if other["alternative"] == "compatible":
            paired(other["fresh"])
            describe(app + " alternative", other["fresh"])
        print(
            "  compile, joint charge, physical run (seconds)",
            *(
                round(x / 1e9, 3)
                for x in (
                    meta["compile_ns"],
                    costs["joint"]["charge_ns"],
                    meta["elapsed_ns"],
                )
            ),
        )


def main():
    check(load("github-first.json")["commit"] == FROZEN, "Wrong first run")
    jobs = load("github-replication.json")["checks"]
    check(
        all(job["conclusion"] == "success" for job in jobs.values()), "Incomplete jobs"
    )
    holdouts()
    panel(jobs)
    replay(jobs)
    print(
        "Verified recorded arithmetic and selected source hashes. This does not rerun the applications."
    )


if __name__ == "__main__":
    main()
