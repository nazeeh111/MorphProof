"""Do not infer successful rollback or coverage from an empty record."""

from pathlib import Path
from runpy import run_path
import pytest


TOOLS = run_path(
    str(Path(__file__).resolve().parents[1] / "experiments/check_results.py")
)


@pytest.mark.parametrize("state", ["none", "host", "resident"])
def test_positive_abi_and_explicit_transfer(state):
    valid = TOOLS["verified_route"]
    p = dict(members=["m:run"], state=state)
    record = dict(
        abi={"m:run": 3},
        rollback=dict(
            same=True, active=True, live_state=True if state != "none" else None
        ),
    )
    assert valid(record, p)
    for bad in ({}, {"same": True}, dict(record["rollback"], active=False)):
        assert not valid(dict(record, rollback=bad), p)
    if state != "none":
        assert not valid(
            dict(record, rollback=dict(record["rollback"], live_state=None)), p
        )
    for count in (0, -1, True, "3"):
        assert not valid(dict(record, abi={"m:run": count}), p)


def test_raw_selection_and_charges_are_recomputed():
    plan = dict(members=["item:calc"], state="none", batch=0, transfer="pack")
    key = TOOLS["digest"](plan)[:12]
    trial = dict(
        status="compatible",
        plan=plan,
        wall_ns=9500,
        violations=[],
        pairs=[[200, 100, 200, 100]] * 5,
    )
    record = dict(development={key: trial}, preparation_ns=500, proposed=1)
    choices = dict(joint=key)
    costs = dict(joint=dict(ids=[key], charge_ns=10000))
    verify = TOOLS["check_trajectory"]
    verify(record, choices, costs)
    with pytest.raises(ValueError, match="choice"):
        verify(record, dict(joint=None), costs)
    costs["joint"]["charge_ns"] -= 1
    with pytest.raises(ValueError, match="charge"):
        verify(record, choices, costs)


def test_one_returning_request_or_a_return_on_a_host_route_is_insufficient():
    checks = TOOLS["load"]("github-audit.json")["checks"]
    notes = checks["regions (mixed)"]["notices"]
    key = notes[-3]["joint"]
    plan = notes[-1]["plans"][key]
    data = next(r["fresh"] for r in notes if r.get("plan") == key)
    check = TOOLS["check_sequence"]
    check(data, plan)
    rows = data["trace"]["successful"]
    assert rows == [[0], [0], [1], [1], [2], [2], [2]]
    rows[4:] = [[1], [1], [1]]
    with pytest.raises(ValueError, match="Insufficient native returns"):
        check(data, plan)
    rows[0] = [1]
    with pytest.raises(ValueError, match="Native return count"):
        check(data, plan)


def test_ci_records_fit_and_cannot_drop_a_trial():
    import json

    folder = Path(__file__).resolve().parents[1] / "experiments"
    publish = run_path(str(folder / "ci_summary.py"))["panel_notices"]
    recover = run_path(str(folder / "read_checks.py"))["panel_records"]
    trials = {}
    for i in range(20):
        plan = dict(
            members=[f"application:fold_{i}"], state="none", batch=0, transfer="pack"
        )
        key = TOOLS["digest"](plan)[:12]
        pairs = [
            dict(
                original_ns=30000001,
                candidate_ns=40000000,
                original_cpu_ns=29000000,
                candidate_cpu_ns=40000000,
            )
        ] * 5
        trials[key] = dict(
            status="compatible",
            plan=plan,
            pairs=pairs,
            wall_ns=1000000000,
            violations=[],
        )
    policies = {
        f"p{i}": [
            dict(attempt=k, cost_ns=1000 + (j + 1) * 1000000000)
            for j, k in enumerate(list(trials)[i * 4 : i * 4 + 4])
        ]
        for i in range(5)
    }
    histories = dict(
        trials=trials,
        plans=24,
        preparation_ns=1000,
        key="0" * 64,
        probes="1" * 64,
        build=dict(elapsed_ns=300),
        environment={},
        strategies=policies,
    )
    lines = publish(
        histories,
        {p: None for p in policies},
        {},
        dict(status="inapplicable"),
        {},
        90000000000,
    )
    assert len(lines) <= 10 and max(map(len, lines)) <= 4000
    parts = [json.loads(s) for s in lines]
    restored = recover(parts[::-1])
    TOOLS["check_trajectory"](restored[0], restored[-3], restored[-2])
    with pytest.raises(ValueError, match="Missing|Incomplete"):
        recover(parts[1:])
