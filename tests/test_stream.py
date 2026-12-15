"""Exercise the stateful, fused boundary on registered Python objects."""

from __future__ import annotations

from copy import deepcopy
import importlib
from pathlib import Path
import shutil
import sys

import pytest

from morphproof.app.bindings import Router, DomainError
from morphproof.app.build import compile_source
from morphproof.app.challenge import difference, route_check
from morphproof.app.decision import alternatives, order
from morphproof.app.lower import emit, generate
from morphproof.app.routing import check_transfer
from morphproof.app.spec import application, cases, observed
from morphproof.app.survey import collect, run


ROOT = Path(__file__).resolve().parents[1] / "examples" / "telemetry"
native = pytest.mark.skipif(not shutil.which("rustc"), reason="needs rustc")
KEY = "meter:submit"


@pytest.fixture(scope="module")
def workload(tmp_path_factory):
    directory = tmp_path_factory.mktemp("stream") / "native"
    m, files, _ = application(ROOT / "fused.json")
    targets, missed = emit(directory, m, files)
    assert not missed
    compile_source(directory)
    rows = cases(ROOT / "challenge.json")
    rows[4]["args"][1]["repeat"] = 3
    survey = collect(m, files, rows)
    return directory, targets, m, files, rows, survey


@native
@pytest.mark.parametrize("state", ["resident", "host"])
def test_matched_full_sequence_with_state_placement(workload, state):
    directory, targets, m, files, rows, survey = workload
    pool = alternatives(targets, survey["graph"])
    plans = [p for p in pool if KEY in p["members"]]
    assert len(plans) == 2 and all(p["members"] == [KEY] for p in plans)
    assert order(pool, targets, survey["graph"], [], "joint")
    plan = next(p for p in plans if p["state"] == state)
    options = dict(plan=plan, candidate=str(directory))
    profile = run(m, files, rows, "profile", **options)
    route_check(targets, survey["graph"], plan, profile)
    assert difference(survey["observations"], profile["observations"]) is None
    assert profile["abi"] == {KEY: len(rows)}
    assert not any(
        name in profile["graph"]["nodes"]
        for name in ("meter:calibrate", "meter:envelope", "meter:Meter.update", KEY)
    )
    n = len(rows)
    before = run(m, files, rows * 3, "rollback")
    after = run(m, files, rows * 3, "rollback", rollback=[n, 2 * n], **options)
    assert difference(before["observations"], after["observations"]) is None
    check_transfer(targets, plan, before, after, n)
    copied = profile["routes"]["copied_bytes"]
    assert copied > 0
    # Missing readings never return a scalar.
    payload = 8 * (3 + 2 + 2 + 0 + 21 + 1) + 8 * (n - 1)
    assert copied == payload + (32 if state == "resident" else 32 * n)
    broken = deepcopy(after)
    broken["transitions"][1]["live"] = {}
    with pytest.raises(ValueError, match="live"):
        check_transfer(targets, plan, before, broken, n)


@native
def test_old_objects_public_keys_and_latest_fields(workload, monkeypatch):
    directory = workload[0]
    monkeypatch.syspath_prepend(str(ROOT))
    sys.modules.pop("meter", None)
    m = importlib.import_module("meter")
    original = m.submit
    m.submit("old", [0.52])
    obj = m.meters["old"]
    before = obj.level
    untouched = m.Meter.update
    router = Router(
        directory, dict(members=[KEY], state="resident", transfer="pack", batch=0)
    )
    with router:
        assert m.Meter.update is untouched
        cached = m.submit
        out = m.submit(channel="old", samples=[1.0])
        assert list(out) == ["channel", "level", "peak"]
        assert (
            out["level"]
            == before * 0.875 + abs((1.0 - 0.125) * 2.5) * 0.125
            == obj.level
        )
        with pytest.raises(ValueError, match="no readings"):
            m.submit(7, [])
        assert m.meters[7].level == 0.0
        obj.level = 8.0
        assert m.submit("old", [0.125])["level"] == 7.0
        for i in range(6):
            m.submit(i, [0.0])
        with pytest.raises(DomainError, match="bound"):
            m.submit("overflow", [1.0])
        assert len(m.meters) == 8
    assert m.submit is original and obj is m.meters["old"]
    assert vars(obj)["level"] == 7.0
    assert cached("old", [0.125])["level"] == 6.125
    assert router.counts["original:" + KEY] == 1
    sys.modules.pop("meter")


@native
def test_lookup_without_creation_and_scalar_result(tmp_path, monkeypatch):
    m, files, _ = application(ROOT / "fused.json")
    files["meter.py"] = (
        files["meter.py"].split(b"def submit(")[0]
        + b"""
def submit(name, data):
    device = meters[name]
    return device.update(rectify(data))
"""
    )
    (tmp_path / "meter.py").write_bytes(files["meter.py"])
    folder = tmp_path / "build"
    targets, declined = emit(folder, m, files)
    assert KEY in targets and not declined
    compile_source(folder)
    monkeypatch.syspath_prepend(str(tmp_path))
    sys.modules.pop("meter", None)
    mod = importlib.import_module("meter")
    a, b = mod.Meter(), mod.Meter()
    mod.meters["a"] = a
    with Router(folder, dict(members=[KEY], state="host", transfer="pack", batch=0)):
        with pytest.raises(KeyError):
            mod.submit("b", [0.0])
        assert observed(mod.submit("a", [-4.0, 1.0])) == observed(b.update([4.0, 1.0]))
    assert vars(a) == vars(b)
    sys.modules.pop("meter")


@pytest.mark.parametrize(
    ("old", "bad"),
    [
        ("if channel not in meters:", "if channel in meters:"),
        ("meters[channel] = Meter()", "meters[channel] = object()"),
        ("instance = meters[channel]", "instance = meters['other']"),
        ('return {"channel": channel', 'return {"channel": samples'),
        ("instance.update(envelope(samples))", "instance.update(samples)"),
        ("instance.update(envelope(samples))", "instance.update(envelope(samples[:]))"),
        (
            "instance.update(envelope(samples))",
            "instance.update(envelope(samples)) + 1.0",
        ),
        (
            "level = instance.update",
            "instance.update(samples)\n    level = instance.update",
        ),
        ("self.peak = v", "self.peak = values[0]"),
        ("abs(sample)", "abs(sample) + len(values)"),
    ],
)
def test_unsupported_entry_does_not_qualify(old, bad):
    m, files, _ = application(ROOT / "fused.json")
    assert old.encode() in files["meter.py"]
    files["meter.py"] = files["meter.py"].replace(old.encode(), bad.encode())
    _, targets, declined = generate(m, files)
    assert KEY not in targets and KEY in declined
