"""Budget-matched development ablations and independent application timings.

Usage: python experiments/panel.py png runs/panel-png --budget 4
Each distinct physical trial runs once. Strategies are charged its full cost.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import platform
import os
import sys
import importlib.metadata
from time import perf_counter_ns

from morphproof.app.build import compile_source
from morphproof.app.comparison import compare_workload
from morphproof.app.challenge import Challenge, difference, metrics
from morphproof.app.decision import alternatives, choose, order, restrict, summary
from morphproof.app.lower import emit
from morphproof.app.spec import application, cases, canonical, digest, save
from morphproof.app.routing import check_transfer
from morphproof.app.study import method
from morphproof.app.survey import collect, run, validate_reference


BASE = Path(__file__).resolve().parents[1]
STRATEGIES = [
    "joint",
    "fixed",
    "hottest",
    "outermost",
    "ranked-self",
    "ranked-outer",
    "split",
    "no-batch",
    "no-threshold",
    "copy",
    "host",
]


def environment():
    packages = {}
    for key in ("numpy", "scipy", "Pillow"):
        try:
            packages[key] = importlib.metadata.version(key)
        except importlib.metadata.PackageNotFoundError:
            pass
    return dict(
        python=sys.version.split()[0],
        system=platform.system(),
        machine=platform.machine(),
        cores=os.cpu_count(),
        dependencies=packages,
        method=method(),
        commit=os.environ.get("GITHUB_SHA"),
    )


def rollback(tester, plan, result):
    length = len(tester.rows)
    sequence = tester.rows * 3
    a = tester.call(None, "rollback", result["executions"], rows=sequence)
    validate_reference(sequence, a["observations"])
    b = tester.call(
        plan,
        "rollback",
        result["executions"],
        rows=sequence,
        rollback=[length, 2 * length],
    )
    same = difference(a["observations"], b["observations"]) is None
    try:
        check_transfer(tester.targets, plan, a, b, length)
    except ValueError as exc:
        result["rollback"] = dict(same=same, active=False, error=str(exc))
        return False
    has_state = any(
        tester.targets[k]["kind"] in ("state", "state-pipeline")
        for k in plan["members"]
    )
    result["rollback"] = dict(
        same=same, active=True, live_state=True if has_state else None
    )
    return same


PRELOAD = {
    "png": ["PIL.Image", "PIL.PngImagePlugin"],
    "array": ["numpy"],
    "subarray": ["numpy"],
    "telemetry": ["numpy", "scipy.signal"],
}


def alternative(app, m, files, rows, survey):
    """Benchmark a strong existing native implementation behind the same public API."""
    path = BASE / "experiments" / "alternatives" / f"{app}.py"
    if not path.is_file():
        return {"status": "inapplicable"}
    alt_manifest = dict(m, dependencies=PRELOAD[app])
    alt = dict(files)
    alt[m["entry"].split(":")[0] + ".py"] = path.read_bytes()
    ledger = []
    pairs = []
    for i in range(5):
        pair = {}
        for original in (True, False) if i % 2 == 0 else (False, True):
            side = "original" if original else "candidate"
            started = perf_counter_ns()
            try:
                r = run(
                    m if original else alt_manifest,
                    files if original else alt,
                    rows,
                    "time",
                )
            except (ValueError, RuntimeError) as error:
                ledger.append(
                    dict(
                        side=side,
                        mode="time",
                        wall_ns=perf_counter_ns() - started,
                        planned_calls=len(rows),
                        error=str(error),
                    )
                )
                return {"status": "error", "error": str(error), "executions": ledger}
            mismatch = difference(survey["observations"], r.pop("observations"))
            ledger.append(dict(side=side, mode="time", **r))
            if mismatch:
                return {
                    "status": "incompatible",
                    "mismatch": mismatch,
                    "executions": ledger,
                }
            pair[side + "_ns"] = sum(r["elapsed_ns"])
            pair[side + "_cpu_ns"] = sum(r["cpu_ns"])
        pairs.append(pair)
    return dict(
        status="compatible",
        pairs=pairs,
        summary=summary(pairs),
        metrics=metrics(ledger, rows),
        executions=ledger,
    )


def panel(app, root, destination, budget):
    if not 1 <= budget <= 64:
        raise ValueError("Budget is 1–64")
    start = perf_counter_ns()
    destination.mkdir(parents=True, exist_ok=False)
    manifest = {"stream": "fused.json", "mixed": "mixed.json"}.get(
        app, "application.json"
    )
    prefix = "mixed-" if app == "mixed" else ""
    m, files, key = application(root / manifest)
    probes = cases(root / (prefix + "probe.json"))
    train = collect(m, files, probes)
    save(destination / "profile.json", train)
    folder = destination / "candidate"
    targets, declined = emit(folder, m, files)
    graph = train["graph"]
    pool = alternatives(targets, graph)
    receipt = compile_source(folder) if pool else None
    tester = Challenge(m, files, probes, train, folder, targets)
    result = dict(
        application=app,
        environment=environment(),
        key=key,
        declined=declined,
        build=receipt,
        preparation_ns=perf_counter_ns() - start,
        probes=digest(canonical(probes)),
        plans=len(pool),
        budget=budget,
        strategies={},
        trials={},
    )
    histories = {}
    # Round robin by attempt, with fixed per-round rotation. Candidate feedback
    # is visible only to strategies that would have paid for that trial.
    for i in range(budget):
        for strategy in (
            STRATEGIES[i % len(STRATEGIES) :] + STRATEGIES[: i % len(STRATEGIES)]
        ):
            prior = histories.setdefault(strategy, [])
            remaining = restrict(pool, strategy, targets, graph)
            pending = [p for p in remaining if not any(t["plan"] == p for t in prior)]
            if not pending:
                continue
            rank = order(pending, targets, graph, prior, strategy)[0]
            pid = rank["id"]
            if pid not in result["trials"]:
                trial = tester.test(rank["plan"])
                trial.update(plan=rank["plan"])
                result["trials"][pid] = trial
                print(app, pid, trial["status"], trial.get("summary"), flush=True)
                save(destination / "development.json", result)
            prior.append({**rank, **result["trials"][pid]})
    for strategy, history in histories.items():
        curve = []
        for i in range(1, len(history) + 1):
            chosen = choose(history[:i])
            curve.append(
                dict(
                    attempt=history[i - 1]["id"],
                    selection=chosen["id"] if chosen else None,
                    adjustment=history[i - 1]["adjustment"],
                    cost_ns=result["preparation_ns"]
                    + sum(t["wall_ns"] for t in history[:i]),
                )
            )
        result["strategies"][strategy] = curve
    save(destination / "development.json", result)
    selections = {
        key: curve[-1]["selection"] if curve else None
        for key, curve in result["strategies"].items()
    }
    save(
        destination / "freeze.json",
        dict(
            selections=selections,
            method=method(),
            dev=digest((destination / "development.json").read_bytes()),
        ),
    )
    rows = cases(root / (prefix + "challenge.json"))
    final = collect(m, files, rows)
    if {x["input_sha256"] for x in train["observations"]} & {
        x["input_sha256"] for x in final["observations"]
    }:
        raise ValueError("Development overlap")
    save(destination / "fresh.json", final)
    tester = Challenge(m, files, rows, final, folder, targets)
    fresh = {}

    # A library failure must not erase already completed native trials.
    def checkpoint(other, status):
        save(
            destination / "evaluation.json",
            dict(
                status=status,
                challenge_sha256=digest(canonical(rows)),
                fresh=fresh,
                alternative=other,
                total_physical_ns=perf_counter_ns() - start,
            ),
        )

    checkpoint({"status": "pending"}, "evaluating")
    for pid in sorted(set(selections.values()) - {None}):
        plan = result["trials"][pid]["plan"]
        outcome = tester.test(plan, shrink=False)
        fresh[pid] = outcome
        outcome["deploy"] = bool(
            outcome["status"] == "compatible"
            and rollback(tester, plan, outcome)
            and outcome["summary"]["useful"]
            and not outcome.get("violations")
        )
        checkpoint({"status": "pending"}, "evaluating")
    library = "telemetry" if app in ("stream", "mixed") else app
    other = alternative(library, m, files, rows, final)
    checkpoint(other, "comparing")
    winner = selections["joint"]
    if winner and fresh[winner]["deploy"] and other["status"] == "compatible":
        # Additional pairs on the same fresh public calls. Never feed them
        # back into the selected plan or the original acceptance decision.
        other["direct"] = compare_workload(
            tester,
            result["trials"][winner]["plan"],
            (BASE / "experiments" / "alternatives" / f"{library}.py").read_bytes(),
            PRELOAD[library],
        )
    checkpoint(other, "complete")
    return selections


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "app",
        choices=["png", "array", "telemetry", "qr", "subarray", "stream", "mixed"],
    )
    parser.add_argument("destination", type=Path)
    parser.add_argument("--budget", type=int, default=4)
    args = parser.parse_args()
    name = "telemetry" if args.app in ("stream", "mixed") else args.app
    print(panel(args.app, BASE / "examples" / name, args.destination, args.budget))
