"""Recompute the public timing gates and check receipts without importing MorphProof."""

from __future__ import annotations

from hashlib import sha256
import gzip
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
    local = load("agents/replication/evaluation.json")
    check(
        local["freeze"] == FROZEN
        and local["method"] == METHOD
        and local["arms"].keys() == attempts.keys(),
        "Local replication",
    )
    for arm, result in local["arms"].items():
        check(
            result["components"] == dict(checked=240, failures=[])
            and result["status"] == "compatible",
            arm,
        )
        for phase in ("development", "fresh"):
            paired(result[phase])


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


def verified_route(data, plan):
    counts = data.get("abi", {})
    if (
        not counts
        or set(counts) != set(plan["members"])
        or any(type(n) is not int or n <= 0 for n in counts.values())
    ):
        return False
    rollback = data.get("rollback")
    if not isinstance(rollback, dict) or set(rollback) != {
        "same",
        "active",
        "live_state",
    }:
        return False
    return (
        rollback["same"] is True
        and rollback["active"] is True
        and rollback["live_state"] is (True if plan["state"] != "none" else None)
    )


def check_trajectory(record, choices, costs):
    runs = record["development"]
    winners = {}
    for key, trial in runs.items():
        check(digest(trial["plan"])[:12] == key, "Plan identity")
        check(trial["wall_ns"] > 0, "Missing trial charge")
        if trial["status"] != "compatible" or trial["violations"]:
            continue
        pairs = trial["pairs"]
        check(len(pairs) == 5 and all(min(p) > 0 for p in pairs), "Development timing")
        gain = [a / b for a, b, _, _ in pairs]
        cpu = [x / y for _, _, x, y in pairs]
        if sum(x > 1 for x in gain) >= 4 and min(median(gain), median(cpu)) >= 1.05:
            winners[key] = (
                median(b for _, b, _, _ in pairs),
                len(trial["plan"]["members"]),
                key,
            )
    used = set()
    for policy, entry in costs.items():
        keys = entry["ids"]
        check(len(set(keys)) == len(keys) and set(keys) <= runs.keys(), policy)
        used.update(keys)
        check(
            entry["charge_ns"]
            == record["preparation_ns"] + sum(runs[k]["wall_ns"] for k in keys),
            policy + " charge",
        )
        options = [winners[k] for k in keys if k in winners]
        check(
            choices[policy] == (min(options)[2] if options else None),
            policy + " choice",
        )
    check(used == runs.keys() and len(runs) <= record["proposed"], "Unaccounted trial")


def check_sequence(data, plan):
    trace = data["trace"]
    members = plan["members"]
    n = len(data["request_ids"])
    check(n >= 2 and trace["phases"] == ["rollback", "enable", "rollback"], "Switches")
    check(trace["observations_match"] is True, "Three-phase observations")
    for k in ("logical", "units", "native", "python"):
        check(
            len(trace[k]) == 3 * n and all(len(r) == len(members) for r in trace[k]), k
        )
    total = [0] * len(members)
    successes = trace["successful"]
    check(
        len(successes) == n and all(len(row) == len(members) for row in successes),
        "Missing return counters",
    )
    returned = [set() for _ in members]
    kept = []
    for i in range(3 * n):
        fallback = bool(
            "min_native_items" in plan and trace["items"][i] < plan["min_native_items"]
        )
        if i < n and fallback:
            kept.append(data["request_ids"][i])
        host = n <= i < 2 * n or fallback
        for j in range(len(members)):
            count = trace["logical"][i][j]
            units = trace["units"][i][j]
            check(
                units >= count >= 0 and (plan["batch"] or units == count),
                "Unexpected batch count",
            )
            total[j] += 0 if host else units
            check(trace["python"][i][j] == (count if host else 0), "Host route")
            if i < n:
                now = successes[i][j]
                check(type(now) is int, "Invalid return counter")
                delta = now - (successes[i - 1][j] if i else 0)
                check(0 <= delta <= (0 if host else count), "Native return count")
                if delta:
                    returned[j].add(data["request_ids"][i])
        check(total == trace["native"][i], "Native route")
    check(all(len(ids) >= 2 for ids in returned), "Insufficient native returns")
    check(kept == data["retained_requests"], "Retained calls")
    check(trace["profiled_python"] == trace["python"][:n], "Profile path")
    check(
        len(trace["active_native"]) == 7
        and all(x == trace["native"][:n] for x in trace["active_native"]),
        "Measured paths",
    )
    check(
        trace["native"][n - 1] == [data["abi"][k] for k in members], "Final ABI counts"
    )
    if plan["state"] != "none":
        a, b = trace["original_receivers"], trace["tested_receivers"]
        check(len(a) == len(b) == n * 3, "Missing update evidence")
        changes = [set(), set(), set()]
        for i, (left, right) in enumerate(zip(a, b)):
            check(len(left) == len(right), "Changed update count")
            for before, after in zip(left, right):
                check(
                    before[:2] == after[:2]
                    and before[3:] == after[3:]
                    and before[2] is False,
                    "Changed receiver or state",
                )
                expected = not (n <= i < 2 * n or data["request_ids"][i % n] in kept)
                check(after[2] is expected, "Receiver route")
                if expected == (i // n != 1) and before[3] != before[4]:
                    changes[i // n].add(tuple(before[:2]))
        check(bool(set.intersection(*changes)), "No shared changing receiver")


def requests(data):
    calls = data["request_ids"]
    check(
        set(data["request_ns"]) == {"original", "candidate"}
        and len(set(calls)) == len(calls) > 0,
        "Request identities",
    )
    for side, samples in data["request_ns"].items():
        check(
            len(samples) == 5
            and all(
                len(r) == len(calls) and all(type(ns) is int and ns > 0 for ns in r)
                for r in samples
            ),
            "Invalid request duration",
        )
        entry = median(sum(r) for r in samples)
        metrics = data["metrics"][side]
        check(metrics["calls_per_second"] == len(calls) * 1e9 / entry, "Throughput")
        check(
            metrics["median_worker_ns"] >= entry
            and metrics["median_load_ns"] >= 0
            and metrics["median_attach_ns"] >= 0,
            "Worker duration",
        )
        check(
            [sum(r) for r in samples] == [p[side + "_ns"] for p in data["pairs"]],
            "Latency totals",
        )
    slow = [
        name
        for i, name in enumerate(calls)
        if median(
            a[i] / max(1, b[i])
            for a, b in zip(
                data["request_ns"]["original"], data["request_ns"]["candidate"]
            )
        )
        < 1
    ]
    check(slow == data["regressions"], "Request regressions")


def panel(jobs, method=METHOD, apps=("png", "qr", "array", "telemetry")):
    for app in apps:
        notes = jobs[f"regions ({app})"]["notices"]
        trials = {r["plan"]: r for r in notes if isinstance(r, dict) and "plan" in r}
        choices, costs, meta = notes[-3:]
        check(meta["environment"]["method"] == method, app)
        raw = isinstance(notes[0], dict) and "development" in notes[0]
        if raw:
            check_trajectory(notes[0], choices, costs)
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
                and not data.get("violations")
                and verified_route(data, meta["plans"][pid])
            )
            if raw:
                requests(data)
                if t["deploy"]:
                    check_sequence(data, meta["plans"][pid])
            check(
                t["deploy"] is passed
                and set(data["abi"]) == set(meta["plans"][pid]["members"]),
                pid,
            )
        joint = choices["joint"]
        if joint:
            describe(app, trials[joint]["fresh"])
        else:
            print(app, "kept original")
        other = next(r for r in notes if isinstance(r, dict) and "alternative" in r)
        if "direct" in other:
            versus = other["direct"]
            check(
                versus["plan"] == joint and trials[joint]["deploy"],
                "Wrong library comparator",
            )
            if versus["status"] == "compatible":
                direct = paired(versus)
                check(
                    versus["native"] == trials[joint]["fresh"]["abi"],
                    "Changed direct execution path",
                )
                useful = direct["useful"] and not versus["violations"]
                check(
                    (versus["advice"] == "review-alternative") == useful,
                    "Incorrect comparison advice",
                )
                print("  selected time over library time", round(direct["speedup"], 3))
        if other["alternative"] == "compatible":
            paired(other["fresh"])
            if raw:
                requests(other["fresh"])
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


def local():
    root = BASE / "local-panel"
    files = load("local-panel/index.json")
    for filename, item in files.items():
        raw = (root / filename).read_bytes()
        if filename.endswith(".gz"):
            raw = gzip.decompress(raw)
        check(
            len(raw) == item["bytes"] and sha256(raw).hexdigest() == item["sha256"],
            filename,
        )
    for app in ("png", "array", "telemetry"):
        frozen = load(f"local-panel/{app}/freeze.json")
        check(frozen["dev"] == files[f"{app}/development.json.gz"]["sha256"], app)
        dev = json.loads(
            gzip.decompress((root / app / "development.json.gz").read_bytes())
        )
        for trial in dev["trials"].values():
            if trial["status"] == "compatible":
                paired(trial)


def external():
    base = Path("external-darwin")
    hosted = load("github-external.json")
    check(
        hosted["commit"] == "f73d4cca33853e808907f996207e7a141a97d18c",
        "Image harness revision",
    )
    notes = hosted["checks"]["holdout"]["notices"]
    freeze = next(x for x in notes if "selected" in x)
    selected = load(base / "selection.json")
    check(
        selected["study_sha256"] == sha(base / "study/study.json"),
        "External selection changed",
    )
    for choice in (selected, freeze):
        check(
            choice["method"]
            == "98da85ef1d24e7e96d45acae50c4e048a545e08aa93dad24dc726423373a38c9",
            "Image engine",
        )
        eligible = []
        for attempt in choice["attempts"]:
            med = paired(attempt)
            if med["useful"] and attempt["status"] == "compatible":
                eligible.append(
                    (
                        med["candidate_ns"],
                        len(attempt["plan"]["members"]),
                        attempt["id"],
                    )
                )
        check(
            min(eligible)[-1] == choice["selected"] == "74566245ebc3",
            "Unexpected development choice",
        )
    for size, count in ((72, 6), (618, 4)):
        folder = base / str(size)
        platform = next(x for x in notes if x.get("size") == size)
        local_result = load(folder / "result.json")
        check(
            platform["selection_sha256"] == digest(freeze)
            and local_result["selection_sha256"] == digest(selected),
            "Wrong frozen selection",
        )
        check(
            len(local_result["sources"]) == count
            and all(
                local_result[key] == platform[key]
                for key in (
                    "sources",
                    "reference",
                    "workload_sha256",
                    "plan",
                    "purpose",
                    "error",
                )
            ),
            "External workload drift",
        )
        survey = load(folder / "accept/survey.json")
        result = load(folder / "accept/acceptance.json")
        check(survey["distinct_returns"] == count, "Incomplete image observations")
        check(
            digest(survey["observations"])
            == result["executions"][0]["observation_sha256"]
            == platform["reference"],
            "Output changed",
        )
        check(
            survey["graph"]["nodes"]["png:Reader.undo_filter"]["calls"] == size * count,
            "Dispatch count",
        )
        check(
            load(base / "filters.json")[str(size)]["totals"] == {"0": size * count},
            "Scanline totals",
        )
        for row in (platform, local_result):
            check(
                row["status"] == "error"
                and row["decision"] == "original"
                and row["reference_filters"] == {}
                and not row["fresh"]["abi"]
                and not row["fresh"]["pairs"],
                "Unobserved Rust work was scored",
            )
            check(row["pillow"]["status"] == "compatible", "Pillow comparison")
            paired(row["pillow"]["fresh"])
            requests(row["pillow"]["fresh"])
        print(
            "External inputs", size, "pixels", count, "images, no native filter calls"
        )


def installed():
    records = load("github-packages.json")["portable"]
    live = load("consumer/png-live.json")
    offline = load("consumer/png-offline.json")
    check(live == records["png_consumer"], "Consumer output differs between platforms")
    check(
        live["status"] == live["rollback"] == "compatible"
        and live["crossings"] == [164, 164, 328]
        and sum(offline["abi"].values()) == 164
        and offline["sequence_calls"] == 9
        and offline["cases"] == 3,
        "Missing original leg",
    )
    check(
        records["meter_consumer"]["crossings"] == [1, 1, 2], "Missing stateful switch"
    )

    def archived(name):
        return json.loads(gzip.decompress((BASE / "consumer" / name).read_bytes()))

    meter = archived("meter-study.json.gz")
    fresh = archived("meter-acceptance.json.gz")
    first = next(
        a for a in meter["generations"][-1]["attempts"] if a["id"] == meter["selected"]
    )
    check(
        paired(first)["useful"] and not paired(fresh)["useful"],
        "Expected different development and fresh gates",
    )
    check(
        fresh["decision"] == "original" and fresh["rollback"] == "compatible",
        "Unexpected release",
    )
    check(fresh["plan"] == first["plan"], "Changed plan")


def node_examples():
    for app in ("sensor", "cascade"):
        root = Path("node") / app
        final = load(root / "result.json")
        check(
            final["build_sha256"] == sha(root / "build.json"),
            "Changed Node build record",
        )
        for sample, n in [(load(root / "development.json"), 3), (final, 2)]:
            check(paired(sample)["useful"], "Recorded Node timing gate")
            rows = sample["executions"]
            check(
                len(rows) == 10
                and all(
                    row["observations"] == rows[0]["observations"]
                    and row["native_calls"]
                    == row["abi_calls"]
                    == (n if row["side"] == "native" else 0)
                    and row["rollback"]
                    for row in rows
                ),
                app + " observations",
            )
    extra = load("node/loop.json")
    check(
        extra["status"] == "compatible" and len(extra["rounds"]) == 5,
        "Incomplete loop comparison",
    )
    for name, summary in extra["comparisons"].items():
        a, b = name.split("_over_")
        pairs = [
            dict(
                original_ns=p[a]["elapsed_ns"],
                candidate_ns=p[b]["elapsed_ns"],
                original_cpu_ns=p[a]["cpu_ns"],
                candidate_cpu_ns=p[b]["cpu_ns"],
            )
            for p in extra["rounds"]
        ]
        paired(dict(summary=summary, pairs=pairs))


def audit():
    failed = load("first-direct-panel.json")
    check(
        failed["conclusion"] == "failure"
        and len([x for x in failed["jobs"] if x["conclusion"] == "failure"]) == 6,
        "Missing failed jobs",
    )
    method = "ac89bf26ff5601d98a58de71141adb61e6f3ae750ca7b2e46ca67f8753975962"
    first = load("first-direct-completed-jobs.json")
    check(first["commit"] == failed["headSha"], "First panel revision")
    panel(first["checks"], method, ("qr",))
    data = load("github-audit.json")
    jobs = data["checks"]
    revision = "b32fd23e0d12019843abe42eb7df5d1c5e9c9eba"
    check(
        data["commit"] == revision
        and len(jobs) == 10
        and all(r["conclusion"] == "success" for r in jobs.values()),
        "Incomplete replication",
    )
    apps = ("png", "qr", "array", "telemetry", "stream", "mixed", "subarray")
    print("Direct comparisons and route evidence")
    panel(jobs, method, apps)
    for app in apps:
        records = jobs[f"regions ({app})"]["notices"]
        check(
            records[-1]["environment"]["commit"] == revision
            and "development" in records[0],
            app + " provenance",
        )
        check(
            len(records[-3]) == 11 and records[-3]["joint"] == records[-3]["fixed"],
            app + " policy result",
        )
        direct = (
            next(r["direct"] for r in records if "direct" in r)
            if app not in ("qr", "telemetry")
            else None
        )
        if direct:
            check(direct["status"] == "compatible", app + " direct comparison")
    for result in (data, first):
        records = result["checks"]["portability"]["notices"]
        table = next(r for r in records if isinstance(r, dict) and "node_trial" in r)
        for name, score in table["node_trial"].items():
            a, b = name.split("_over_")
            pairs = [
                dict(
                    original_ns=r[a][0],
                    candidate_ns=r[b][0],
                    original_cpu_ns=r[a][1],
                    candidate_cpu_ns=r[b][1],
                )
                for r in table["samples"]
            ]
            paired(dict(summary=score, pairs=pairs))
        for row in table["samples"]:
            check(
                row["rust"][4] == 2 * (table["passes"] + 7)
                and row["loop"][4] == row["map"][4] == 0,
                "Node native counters",
            )
        paired(
            next(
                r for r in records if isinstance(r, dict) and "pillow_vs_selection" in r
            )
        )
        cascade = next(r for r in records if isinstance(r, dict) and "cascade" in r)
        check(
            paired(cascade)["useful"] and cascade["rollback"] == "compatible",
            "Map pipeline",
        )


def photo_choice(start):
    folder = Path("../../examples/png")
    spec = load(folder / "application.json")
    source_hashes = {name: sha(folder / name) for name in spec["sources"]}
    check(
        start["method"]
        == start["environment"]["method"]
        == "f7c0f1b04705c7c9db01be3e92e2f9a4df09d4090a2618b10758ad9752b07b68"
        and start["source_revision"] == "a160f384523ac70173d069954b7084bee79fb68e"
        and start["application"]
        == digest([spec, source_hashes])
        == "ce6bef978c2ebb3a748589b4e91e8c69c8df7d792b2f83b09b7830f49b8dec5e"
        and start["probes"]
        == sha(folder / "probe.json")
        == "9a08631444e2410ee1fcd9e3a985ac0beeb7b7c1d5b5b1202f20dc3a903934ef",
        "Scientific workload freeze",
    )
    trials = start["attempts"]
    check(
        len(trials) == 2
        and start["build_ns"] > 0
        and start["prepare_ns"] > 0
        and start["elapsed_ns"]
        >= start["build_ns"] + start["prepare_ns"] + sum(t["wall_ns"] for t in trials),
        "Development budget",
    )
    choices = []
    for row, transfer in zip(trials, ("borrow", "copy")):
        plan = dict(
            members=sorted(spec["regions"]), transfer=transfer, state="none", batch=0
        )
        check(
            row["plan"] == plan
            and digest(plan)[:12] == row["id"]
            and row["wall_ns"] > 0,
            "Development plan",
        )
        if row["status"] != "compatible":
            continue
        score = paired(row)
        if score["useful"] and not row["violations"]:
            choices.append((score["candidate_ns"], len(plan["members"]), row["id"]))
    check(
        choices
        and min(choices)[2] == start["selected"]
        and start["decision"] == "candidate",
        "Selection",
    )
    return next(r["plan"] for r in trials if r["id"] == start["selected"])


def photo_reference(s, obs):
    """Reconstruct the argument binding and typed output graph for decode.read."""
    check(
        sum(s["filters"].values()) == s["height"]
        and s["bits"] == 8
        and s["color"] in (0, 2)
        and set(s["filters"]) <= {"sub", "up", "average", "paeth"}
        and all(type(n) is int and n > 0 for n in s["filters"].values()),
        "Filter census",
    )
    image = ["bytes", s["size_bytes"], s["sha256"]]
    bound = ["dict", 0, [[["str", "image"], image]]]
    check(
        obs["input_sha256"] == digest(bound)
        and obs["id"] == s["name"]
        and obs.get("returns") is True
        and "raises" not in obs
        and obs["effects"] == dict(events=[], files=[])
        and obs["state"] == ["dict", 0, []],
        "Reference input or effects",
    )
    w, h = s["width"], s["height"]
    channels = {0: 1, 2: 3}[s["color"]]
    pixels = obs["after"][2][2][2][3][2]
    result = [
        ["int", w],
        ["int", h],
        ["int", channels],
        ["bytes", w * h * channels, pixels],
    ]
    owners = [["tuple", 0, [["ref", 1], ["ref", 2]]], ["ref", 1], ["ref", 2]]
    expected = [
        "tuple",
        3,
        [
            ["list", 1, [image]],
            ["dict", 2, []],
            ["tuple", 4, result],
            ["tuple", 5, owners],
        ],
    ]
    check(obs["after"] == expected, "Typed output or alias graph")
    return pixels


def photo_routes(sources, ref, plan, entry, remaining):
    routes, trace = entry["routes"], entry["trace"]
    members = plan["members"]
    check(
        entry["purpose"] == "first-use"
        and entry["rollback"] == "compatible"
        and entry["coverage_gaps"] is None
        and entry["retained_requests"] == []
        and not routes.get("native_failures")
        and not any(k.startswith("original:") for k in routes),
        "Native failure, fallback or incomplete acceptance",
    )
    check(
        set(ref["calls"]) == set(entry["abi"]) == set(members)
        and trace["names"] == members
        and remaining["decode:read"] == len(sources)
        and remaining["png:Reader.undo_filter"] == ref["dispatches"],
        "Missing filter or wrong counter labels",
    )
    check_sequence(entry, plan)
    check(
        trace["successful"] == trace["native"][: len(sources)], "Missing native returns"
    )
    for prefix in ("native:", "success:"):
        counts = {
            k[len(prefix) :]: v for k, v in routes.items() if k.startswith(prefix)
        }
        check(counts == entry["abi"], "Profile counter disagrees with compiled count")
    for column, name in enumerate(members):
        per_file = [
            s["filters"].get(name.removeprefix("png:undo_filter_"), 0) for s in sources
        ]
        check(
            sum(per_file) == ref["calls"][name] == entry["abi"][name], "Reference rows"
        )
        check(remaining.get(name, 0) == 0, "Residual Python calls")
        check(
            [values[column] for values in trace["logical"]] == 3 * per_file,
            "Per-file coverage",
        )
    decoded = sum(
        s["height"] * s["width"] * ({0: 1, 2: 3}[s["color"]]) for s in sources
    )
    check(
        sum(entry["abi"].values()) == routes["crossings"] == ref["dispatches"] == 1727
        and plan["transfer"] == "copy"
        and routes["copied_bytes"] == 3 * decoded,
        "Filter bridge totals",
    )


def verify_photos(tables):
    start = tables["selection"]
    plan = photo_choice(start)
    ref, sources = tables["reference"], tables["sources"]["files"]
    results = ref["observations"]
    ids = [s["name"] for s in sources]
    check(
        ids == ["astronaut", "camera", "coffee", "coins"] == start["files"]
        and len({s["sha256"] for s in sources}) == 4,
        "Changed input list",
    )
    check(digest(results) == ref["result_sha256"] and len(results) == 4, "Reference")
    check(ref["dispatches"] == sum(s["height"] for s in sources), "Dispatcher count")
    pixels = [photo_reference(s, o) for s, o in zip(sources, results, strict=True)]
    route = tables["routing"]
    entry = dict(tables["entry"], trace=route["trace"])
    photo_routes(sources, ref, plan, entry, route["still_python"])
    for name in ("entry", "pillow", "direct"):
        data = tables[name]
        check(
            data["status"] == "compatible" and data["request_ids"] == ids,
            name + " provenance",
        )
        score = paired(data)
        requests(data)
        if name != "entry":
            check(
                data["alternative_sha256"] == sha("../alternatives/png.py"),
                "Pillow entry",
            )
            check(
                (data["advice"] == "review-alternative")
                == (score["useful"] and not data["violations"]),
                "Advice",
            )
        else:
            check(
                (data["decision"] == "candidate")
                == (score["useful"] and not data["violations"]),
                "Deployment",
            )
        describe("photo " + name, data)
    check(
        tables["direct"]["roles"]
        == {"original": "selected plan", "candidate": "alternative module"}
        and tables["pillow"]["roles"]
        == {"original": "original application", "candidate": "alternative module"},
        "Wrong baseline",
    )
    check(
        not tables["pillow"]["abi"] and entry["abi"] == tables["direct"]["abi"],
        "Changed comparator",
    )
    delivery = tables["finish"]["delivery"]
    if entry["decision"] == "candidate":
        live, offline = delivery["live"], delivery["offline"]
        count = sum(entry["abi"].values())
        check(
            live["images"] == 4
            and live["entry"] == "decode:read"
            and live["pixel_sha256"] == pixels
            and live["crossings"] == [count, count, 2 * count],
            "Live routing",
        )
        check(
            offline["cases"] == 4
            and offline["abi"] == entry["abi"]
            and offline["sequence_calls"] == 12,
            "Offline coverage",
        )
        check(
            all(r["status"] == r["rollback"] == "compatible" for r in (live, offline)),
            "Consumer",
        )
    else:
        check(not delivery, "Unexpected deployment")


def check_consumer_images(tables, replay):
    """A later, independent installation used borrowing on the same four images."""
    selection = tables["selection"]
    trace = replay["observations"]
    check(
        replay["plan"] == selection["attempts"][0]["plan"]
        and replay["port_sha256"] == selection["build"]["port.rs"]
        and replay["original_restored"] is True
        and len(trace) == 12,
        "Consumer release",
    )
    counters = dict.fromkeys(replay["plan"]["members"], 0)
    for i, r in enumerate(trace):
        active = i // 4 != 1
        image = tables["sources"]["files"][i % 4]
        if active:
            for key in counters:
                counters[key] += image["filters"].get(
                    key.removeprefix("png:undo_filter_"), 0
                )
        check(
            r["active"] is active
            and r["image"] == image["name"]
            and r["abi"] == counters
            and r["crossings"] == sum(counters.values())
            and r["pixel_sha256"]
            == tables["finish"]["delivery"]["live"]["pixel_sha256"][i % 4],
            "Consumer replay at call " + str(i + 1),
        )


def scientific():
    raw = load("github-scientific.json")
    job = raw["checks"]["photographic"]
    check(
        raw["commit"] == "e42691be6a745975e04b25cd86671993999b77a6"
        and job["conclusion"] == "success",
        "Scientific run",
    )
    tables = {key: row for item in job["notices"] for key, row in item.items()}
    check(
        len(tables) == len(job["notices"]) == 8
        and tables["selection"]["environment"]["commit"] == raw["commit"],
        "Missing scientific records",
    )
    verify_photos(tables)
    check_consumer_images(tables, load("consumer/scientific-darwin.json"))
    check(
        tables["entry"]["decision"] == "candidate"
        and tables["direct"]["advice"] == "review-alternative",
        "Changed result",
    )
    pixels = load("independent-pixels.json")
    check(
        pixels["workload_sha256"] == tables["sources"]["workload_sha256"]
        and [i["pixel_sha256"] for i in pixels["images"]]
        == tables["finish"]["delivery"]["live"]["pixel_sha256"],
        "Independent pixel digests differ",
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
    external()
    installed()
    node_examples()
    audit()
    scientific()
    local()
    ablation = json.loads(gzip.decompress((BASE / "sensitivity.json.gz").read_bytes()))
    check(ablation["subjects"]["control"]["first_detected"] is None, "Control mismatch")
    hits = [
        s["first_detected"] for k, s in ablation["subjects"].items() if k != "control"
    ]
    check(len(hits) == ablation["mutants"] == 11, "Missing seeded fault")
    for i, stage in enumerate(ablation["stages"]):
        check(
            ablation["cumulative"][stage]
            == sum(x in ablation["stages"][: i + 1] for x in hits),
            stage,
        )
    print("Post-freeze extension runs")
    extra = load("github-extensions.json")["checks"]
    panel(
        extra,
        "e022c973bb608fd29e816922397a1890b21a14188116d73d7348b8ffd24b5849",
        ("png", "qr", "array", "telemetry", "stream", "subarray"),
    )
    print(
        "Verified recorded arithmetic and selected source hashes. This does not rerun the applications."
    )


if __name__ == "__main__":
    main()
