"""Exercise independent checks on controlled adapter defects, with a working control.

These mutations are chosen by the developer after observing the implementation.
Detection here estimates neither natural bug rates nor general verification power.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import math
from pathlib import Path
import shutil
from time import perf_counter_ns

from morphproof.app.build import compile_source
from morphproof.app.challenge import Challenge, difference, route_check
from morphproof.app.lower import emit
from morphproof.app.routing import check_transfer
from morphproof.app.spec import application, cases, save
from morphproof.app.study import method
from morphproof.app.survey import collect, validate_reference

ROOT = Path(__file__).resolve().parent / "validation"
MAP = "monitor:twice"
STATE = "monitor:Sensor"
PLAN = dict(members=[MAP, STATE], state="resident", transfer="pack", batch=0)
STAGES = ["approximate", "exact", "objects", "effects", "state", "routes", "rollback"]


def variants(text):
    yield "control", text
    target = "                value = self._invoke(key, args)"
    check = (
        "                if key == 'monitor:twice' and args[0]:\n                    "
    )
    if text.count(target) != 1:
        raise ValueError("Review mutation insertion site")
    for name, edit in {
        "arithmetic": "value[0] += 1.0",
        "small-rounding": "if value[0] == 1.0: value[0] += 1e-10",
        "signed-zero": "if value[0] == 0.0: value[0] = 0.0",
        "mutate-input": "args[0].reverse()",
        "alias-result": "if args[0] == value: value = args[0]",
        "extra-output": "print('one extra notification')",
    }.items():
        yield name, text.replace(target, target + "\n" + check + edit)
    prefix = "                "
    for name, edit in {
        "error-message": "if key == 'monitor:twice' and not args[0]: raise ValueError('no readings')",
        "lost-register": "if key == 'monitor:Sensor': args[0].peak = 99.0",
    }.items():
        yield name, text.replace(target, target + "\n" + prefix + edit)
    yield (
        "python-only",
        text.replace(
            target,
            prefix
            + "value = original(*args) if key == 'monitor:twice' else self._invoke(key, args)",
        ),
    )
    yield (
        "offsetting-calls",
        text.replace(
            target,
            """                if key == 'monitor:twice' and args[0]:
                    if args[0][0] == 0.0:
                        self._invoke(key, args)
                        value = self._invoke(key, args)
                    else:
                        value = [x * 2.0 for x in args[0]]
                else:
                    value = self._invoke(key, args)""",
        ),
    )
    yield (
        "ineffective-rollback",
        text.replace(
            "    def rollback(self):", "    def rollback(self):\n        return"
        ),
    )


def response(obs):
    """Project the typed graph to just the numerical output or raised error."""
    if "raises" in obs:
        return obs["raises"]
    args, _, returned, _ = obs["after"][2]
    if returned[0] == "ref":
        # This fixture has a single caller-owned list.
        original = args[2][0]
        if original[1] != returned[1]:
            raise ValueError("Unexpected alias")
        returned = original
    if returned[0] != "list" or not all(t == "float" for t, _ in returned[2]):
        raise ValueError("Unknown result type")
    return [n for _, n in returned[2]]


def close(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a["type"] == b["type"]
    return len(a) == len(b) and all(
        math.isclose(float.fromhex(x), float.fromhex(y), rel_tol=1e-5, abs_tol=1e-8)
        for x, y in zip(a, b)
    )


def detect(tester, report, targets):
    ledger = report["executions"]
    trial = tester.call(PLAN, "profile", ledger)
    actual = trial["observations"]
    report["observations"] = actual
    pairs = [(response(a), response(b)) for a, b in zip(tester.reference, actual)]
    if not all(close(a, b) for a, b in pairs):
        return "approximate"
    if any(a != b for a, b in pairs):
        return "exact"
    problem = difference(tester.reference, actual)
    if problem:
        report["first_difference"] = dict(
            id=problem["id"], field=problem["field"], path=problem["path"]
        )
        return {"after": "objects", "state": "state", "effects": "effects"}[
            problem["field"]
        ]
    try:
        route_check(targets, tester.graph, PLAN, trial)
    except ValueError as err:
        report["route_disagreement"] = str(err)
        return "routes"
    n = len(tester.rows)
    rows = tester.rows * 3
    a = tester.call(None, "rollback", ledger, rows=rows)
    validate_reference(rows, a["observations"])
    b = tester.call(PLAN, "rollback", ledger, rows=rows, rollback=[n, 2 * n])
    try:
        check_transfer(targets, PLAN, a, b, n)
    except ValueError as err:
        report["rollback_disagreement"] = str(err)
        return "rollback"
    if difference(a["observations"], b["observations"]):
        return "rollback"
    return None


def evaluate(out):
    start = perf_counter_ns()
    m, files, key = application(ROOT / "application.json")
    rows = cases(ROOT / "probe.json")
    out.mkdir(parents=True, exist_ok=False)
    report = dict(method=method(), application=key, subjects={}, stages=STAGES)
    evidence = out / "result.json"
    save(evidence, report)
    reference = collect(m, files, rows)
    report["reference"] = reference
    base = out / "original-build"
    targets, declined = emit(base, m, files)
    if declined:
        raise ValueError(declined)
    report["build"] = compile_source(base)
    source = (base / "bindings.py").read_text()
    for name, code in variants(source):
        entry = {
            "status": "incomplete",
            "executions": [],
            "sha256": sha256(code.encode()).hexdigest(),
        }
        report["subjects"][name] = entry
        save(evidence, report)
        folder = out / name
        shutil.copytree(base, folder)
        (folder / "bindings.py").write_text(code)
        tester = Challenge(m, files, rows, reference, folder, targets)
        entry["first_detected"] = detect(tester, entry, targets)
        entry["status"] = "complete"
        print(name, entry["first_detected"], flush=True)
    if report["subjects"]["control"]["first_detected"] is not None:
        raise ValueError("The unmodified control failed")
    mutants = [
        row["first_detected"]
        for name, row in report["subjects"].items()
        if name != "control"
    ]
    report["mutants"] = len(mutants)
    report["cumulative"] = {
        stage: sum(hit in STAGES[: i + 1] for hit in mutants)
        for i, stage in enumerate(STAGES)
    }
    report["elapsed_ns"] = perf_counter_ns() - start
    save(evidence, report)
    print(report["cumulative"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    evaluate(parser.parse_args().destination)
