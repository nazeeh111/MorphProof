"""Test state-transfer evidence and first exposure independently of noisy timings."""

from __future__ import annotations

import json

from morphproof.app import study
from morphproof.app.challenge import Challenge
from morphproof.app.decision import alternatives, restrict
from morphproof.app.spec import save, digest


def test_state_switch_has_to_move_a_live_value():
    k = "signals:Meter"
    changes = [{k: {"1": v}} for v in "abcbde"]
    result = dict(
        transitions=[
            dict(action=a, live=changes[2 * i + 1])
            for i, a in enumerate(["rollback", "enable", "rollback"])
        ],
        live_by_call=changes,
        receivers_by_call=[
            [
                dict(
                    target=k,
                    identity="1",
                    native=i // 2 != 1,
                    before="initial",
                    after=v,
                )
            ]
            for i, v in enumerate("abcbde")
        ],
    )
    assert study.live_transfer(result, [k], 2)
    changes[2][k]["1"] = "b"
    assert not study.live_transfer(result, [k], 2)
    changes[2][k]["1"] = "c"
    result["transitions"][1]["live"] = {}
    assert not study.live_transfer(result, [k], 2)


def test_equal_budget_rankings_exclude_duplicate_coverage():
    targets = {
        "a:run": {"kind": "array", "covers": ["a:stage"], "chunkable": True},
        "a:stage": {"kind": "array", "chunkable": True},
    }
    graph = dict(
        nodes={k: {"calls": 2, "self_ns": 5, "inclusive_ns": 10} for k in targets},
        edges=[],
    )
    choices = alternatives(targets, graph)
    assert len(choices) == 12
    assert len(restrict(choices, "ranked-self", targets, graph)) == 12
    assert len(restrict(choices, "hottest", targets, graph)) == 1
    assert len(restrict(choices, "split", targets, graph)) == 6


def test_repeating_challenge_cannot_turn_failure_into_first_use(tmp_path, monkeypatch):
    root = tmp_path / "study"
    root.mkdir()
    save(root / "study.json", {})
    save(root / "survey.json", {"observations": []})
    save(root / "regions.json", {"targets": {"x": {"kind": "reduce"}}})
    rows = [dict(id=str(i), args=[[float(i)]]) for i in (1, 2)]
    workload = tmp_path / "challenge.json"
    save(workload, rows)
    observed = [dict(id=r["id"], input_sha256=r["id"], returns=True) for r in rows]
    winner = {"plan": {"members": ["x"]}}
    monkeypatch.setattr(
        study,
        "selected_build",
        lambda r: (
            dict(method_sha256="v1", generations=[dict(artifacts={})]),
            {},
            {},
            root,
            winner,
        ),
    )
    monkeypatch.setattr(
        study, "collect", lambda *a: dict(observations=observed, graph={})
    )

    def response(_, plan, **kwargs):
        return dict(status="compatible", executions=[], summary=dict(useful=True))

    def call(_, plan, mode, ledger, **kwargs):
        return dict(
            observations=observed * 3,
            graph={
                "by_request": [
                    {"x": {"calls": 1}} if not plan or 2 <= i < 4 else {}
                    for i in range(6)
                ]
            },
            native_by_call=[{"x": n} for n in [1, 2, 2, 2, 3, 4]],
            abi={"x": 4},
            transitions=[dict(action=x) for x in ["rollback", "enable", "rollback"]],
        )

    monkeypatch.setattr(Challenge, "test", response)
    monkeypatch.setattr(Challenge, "call", call)
    a = study.accept(root, workload, tmp_path / "first")
    b = study.accept(root, workload, tmp_path / "second")
    assert a["decision"] == "candidate" and a["purpose"] == "first-use"
    assert b["decision"] == "original" and b["purpose"] == "replication"
    history = json.loads((root / "exposures.json").read_bytes())
    assert history[0]["receipt"] == digest(
        (tmp_path / "first/acceptance.json").read_bytes()
    )
    assert history[1]["index"] == 2


def test_timing_summary_reports_request_regressions():
    from morphproof.app.challenge import metrics

    records = []
    for side, values in [
        ("original", [10, 10, 10000]),
        ("candidate", [100, 100, 5000]),
    ]:
        records.append(
            dict(
                mode="time",
                side=side,
                elapsed_ns=values,
                peak_rss_bytes=40,
                wall_ns=20_000,
                load_ns=34,
                attach_ns=2,
            )
        )
    data = metrics(records, [dict(id=str(i)) for i in range(3)])
    assert [k["speedup"] for k in data["calls"]] == [0.1, 0.1, 2]
    assert data["candidate"]["calls_per_second"] > data["original"]["calls_per_second"]
