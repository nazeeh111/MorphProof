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
