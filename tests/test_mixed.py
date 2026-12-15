from copy import deepcopy
from pathlib import Path
import json
import shutil

import pytest

from morphproof.app.build import compile_source
from morphproof.app.challenge import difference, route_check
from morphproof.app.decision import alternatives, choose, restrict, violations
from morphproof.app.lower import emit
from morphproof.app.routing import check_transfer
from morphproof.app.spec import application, cases
from morphproof.app.survey import collect, run


ROOT = Path(__file__).resolve().parents[1] / "examples" / "telemetry"


@pytest.mark.skipif(not shutil.which("rustc"), reason="needs rustc")
def test_one_decision_before_dispatch_and_retained_state(tmp_path):
    m, files, _ = application(ROOT / "mixed.json")
    rows = cases(ROOT / "mixed-probe.json")
    for row in rows:
        if len(row["args"]) == 2 and type(row["args"][1]) is dict:
            row["args"][1]["repeat"] = 32
    d = tmp_path / "build"
    targets, missed = emit(d, m, files)
    assert not missed
    compile_source(d)
    survey = collect(m, files, rows)
    pool = alternatives(targets, survey["graph"])
    mixed = [p for p in pool if "min_native_items" in p]
    assert len(mixed) == 2
    assert all(
        p not in restrict(pool, "no-threshold", targets, survey["graph"]) for p in mixed
    )
    plan = next(p for p in mixed if p["state"] == "resident")
    options = dict(candidate=str(d), plan=plan)
    profile = run(m, files, rows, "profile", **options)
    assert difference(survey["observations"], profile["observations"]) is None
    retained = route_check(targets, survey["graph"], plan, profile)
    assert retained == ["short", "missing", "small", "end"]
    assert profile["abi"] == {"meter:submit": 2}
    assert profile["routes"]["retained:meter:submit"] == 4
    assert profile["graph"]["nodes"]["meter:submit"]["calls"] == 4
    bad = deepcopy(profile)
    bad["native_by_call"][0] = {"meter:submit": 1}
    with pytest.raises(ValueError, match="crossed the ABI"):
        route_check(targets, survey["graph"], plan, bad)
    n = len(rows)
    a = run(m, files, rows * 3, "rollback")
    b = run(m, files, rows * 3, "rollback", rollback=[n, 2 * n], **options)
    check_transfer(targets, plan, a, b, n)
    assert b["abi"] == {"meter:submit": 4}
    assert difference(a["observations"], b["observations"]) is None


@pytest.mark.parametrize(
    "rules",
    [
        {"min_speedup": 1.0},
        {"max_request_slowdown": False},
        {"max_request_slowdown": 0.5},
        {"max_peak_rss_bytes": -1},
        {"max_attach_ns": 1.25},
        {"ignore_errors": True},
    ],
)
def test_requirements_can_only_tighten(tmp_path, rules):
    (tmp_path / "example.py").write_text("def f(xs): return sum(xs)")
    manifest = dict(
        schema="morphproof/application@1",
        entry="example:f",
        sources=["example.py"],
        effects="pure",
        performance=rules,
    )
    p = tmp_path / "application.json"
    p.write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        application(p)


def test_limits_veto_faster_aggregate_and_missing_metrics():
    score = dict(speedup=3, cpu_speedup=2.9, useful=True, candidate_ns=100)
    limits = dict(
        min_speedup=2,
        max_request_slowdown=1.5,
        max_peak_rss_bytes=20000000,
        max_attach_ns=2000,
    )
    metrics = dict(
        candidate=dict(peak_rss_bytes=11000000, median_attach_ns=10),
        calls=[dict(id="tiny", speedup=0.5), dict(id="large", speedup=3.0)],
    )
    problems = violations(limits, score, metrics)
    assert problems == [
        dict(rule="max_request_slowdown", id="tiny", required=1.5, observed=2.0)
    ]
    t = dict(id="plan", plan={"members": ["f"]}, status="compatible", summary=score)
    assert choose([t]) == t
    assert choose([dict(t, violations=problems)]) is None
    metrics["calls"][0]["speedup"] = 1
    assert violations(limits, score, metrics) == []
    metrics["candidate"] = dict(peak_rss_bytes=None, median_attach_ns=2345)
    assert {e["rule"] for e in violations(limits, score, metrics)} == {
        "max_peak_rss_bytes",
        "max_attach_ns",
    }
