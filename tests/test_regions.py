"""Fresh native execution through the library used by delivered applications."""

from __future__ import annotations

import gc
import importlib
import itertools
import math
from pathlib import Path
import random
import shutil
import sys
import weakref

import pytest

from morphproof.app.bindings import DomainError, Router
from morphproof.app.build import compile_source
from morphproof.app.challenge import Challenge, difference, route_check
from morphproof.app.decision import alternatives, choose, order, summary
from morphproof.app.lower import emit, generate
from morphproof.app.spec import application, cases, observed, save
from morphproof.app.study import accept, migrate
from morphproof.app.survey import collect, run


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
native = pytest.mark.skipif(shutil.which("rustc") is None, reason="needs rustc")


def make(tmp, example):
    path = EXAMPLES / example
    manifest, files, _ = application(path / "application.json")
    targets, missed = emit(tmp, manifest, files)
    assert targets and not missed
    receipt = compile_source(tmp)
    if sys.platform == "darwin":
        assert "-Cstrip=debuginfo" in receipt["flags"]
        artifact = (tmp / receipt["library"]).read_bytes()
        assert (str(Path.home()) + "/").encode() not in artifact
    return manifest, files, targets


@pytest.fixture(scope="module")
def telemetry(tmp_path_factory):
    root = tmp_path_factory.mktemp("regions") / "meter"
    return root, make(root, "telemetry")


@pytest.fixture
def meter(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES / "telemetry"))
    sys.modules.pop("meter", None)
    mod = importlib.import_module("meter")
    yield mod
    sys.modules.pop("meter", None)


def plan(keys, state="none", transfer="pack", batch=0):
    return dict(members=keys, state=state, transfer=transfer, batch=batch)


@native
@pytest.mark.parametrize("state", ["resident", "host"])
def test_live_state_and_lifetimes(telemetry, meter, state):
    folder, _ = telemetry
    dev = meter.Meter()
    before = dev.update([1.0])
    oracle = meter.Meter()
    assert before == oracle.update([1.0])
    original = meter.Meter.update
    r = Router(folder, plan(["meter:Meter"], state))
    with r:
        active = dev.update
        dev.peak = 7.0
        oracle.peak = 7.0
        assert (
            dev.update(values=[-2.0, 1.5])
            == oracle.level * 0.875**2 - 2 * 0.125 * 0.875 + 1.5 * 0.125
        )
        snapshot = dev.level
        with pytest.raises(ValueError, match="no readings"):
            dev.update([])
        assert dev.level == snapshot
        other = meter.Meter()
        other.update([2.0])
        ref = weakref.ref(other)
        del other
        gc.collect()
        assert ref() is None
        assert dev.peak == 7.0
    assert meter.Meter.update is original
    assert dev.level == snapshot
    assert (
        active([2.0]) == snapshot * 0.875 + 0.25
    )  # cached wrapper now delegates exactly once
    assert r.counts["original:meter:Meter"] == 1
    r.rollback()
    assert r.enable() is r
    assert dev.level == active([dev.level])
    r.rollback()


@native
def test_every_short_call_sequence_across_switches(telemetry, meter):
    directory, _ = telemetry
    r = Router(directory, plan(["meter:Meter"], "resident"))
    alphabet = [[-0.0], [0.5], [-1.0], []]
    count = 0
    for sequence in itertools.product(alphabet, repeat=3):
        for mask in range(8):
            r.rollback()
            expected = meter.Meter()
            outcomes = []
            for call in sequence:
                try:
                    returned = expected.update(call)
                except ValueError as error:
                    returned = str(error)
                outcomes.append((returned, expected.peak, expected.level))
            actual = meter.Meter()
            for step, call in enumerate(sequence):
                r.enable() if mask & (1 << step) else r.rollback()
                try:
                    value = actual.update(call)
                except ValueError as error:
                    value = str(error)
                assert observed((value, actual.peak, actual.level)) == observed(
                    outcomes[step]
                )
            r.rollback()
            assert vars(actual) == vars(expected)
            count += 1
    assert count == 512


@native
def test_telemetry_workers_and_bypass(telemetry):
    directory, (m, files, targets) = telemetry
    rows = cases(EXAMPLES / "telemetry" / "probe.json")
    s = collect(m, files, rows)
    p = plan(["meter:Meter", "meter:envelope"], "resident")
    opts = dict(candidate=str(directory), plan=p)
    result = run(m, files, rows, "profile", **opts)
    assert difference(s["observations"], result["observations"]) is None
    route_check(targets, s["graph"], p, result)
    assert set(result["abi"]) == set(p["members"])
    with pytest.raises(ValueError, match="ABI"):
        route_check(targets, s["graph"], p, dict(result, abi={}))
    with pytest.raises(ValueError, match="still ran"):
        route_check(targets, s["graph"], p, dict(result, graph=s["graph"]))
    result["observations"][0]["state"] = []
    assert difference(s["observations"], result["observations"])["field"] == "state"


@native
def test_numpy_pipeline(tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    d = tmp_path / "numbers"
    make(d, "array")
    monkeypatch.syspath_prepend(str(EXAMPLES / "array"))
    import signal_app

    x = np.array([0.0, -0.0, np.inf, -np.inf, np.nan, 1e200, 0.125] * 10)
    expected = observed(signal_app.report(x))
    for transfer in ["borrow", "copy"]:
        with Router(d, plan(["signal_app:energy"], transfer=transfer, batch=32)) as r:
            assert observed(signal_app.report(x)) == expected
            assert r.counts["crossings"] == 3
            assert not np.shares_memory(signal_app.report(x)[2], x)
            assert not len(signal_app.report(np.array([]))[2])
            for other in [x[::2], x.astype("object"), x.reshape(2, -1)]:
                with pytest.raises(DomainError):
                    signal_app.report(other)
    sys.modules.pop("signal_app")


@native
def test_byte_filters(tmp_path, monkeypatch):
    d = tmp_path / "filters"
    _, _, targets = make(d, "png")
    monkeypatch.syspath_prepend(str(EXAMPLES / "png"))
    sys.modules.pop("png", None)
    import png

    originals = [getattr(png, k.split(":")[1]) for k in targets]
    rng = random.Random(7)
    for transfer in ("borrow", "copy"):
        with Router(d, plan(list(targets), transfer=transfer)):
            for func in originals:
                for stride, n in itertools.product(
                    [1, 2, 3, 4, 6, 8], [1, 3, 16, 31, 1024]
                ):
                    row = bytearray(rng.randbytes(n))
                    prior = bytearray(rng.randbytes(n))
                    before = prior[:]
                    expected = row[:]
                    func(stride, expected, prior, expected)
                    now = getattr(png, func.__name__)
                    assert now(stride, row, prior, result=row) is None
                    assert row == expected and prior == before
                    with pytest.raises(DomainError):
                        now(stride, row, prior, row[:])
                    with pytest.raises(DomainError):
                        now(stride, row, row, row)
    sys.modules.pop("png")


@native
def test_identical_unfiltered_png_outputs_cannot_qualify(tmp_path):
    from runpy import run_path
    case = run_path(str(EXAMPLES / "png" / "images.py"))["case"]
    d = tmp_path / "unused-filters"
    m, files, targets = make(d, "png")
    rows = [case(4, 10, [0], 91), case(17, 8, [0], 0)]
    ref = collect(m, files, rows)
    outcome = Challenge(m, files, rows, ref, d, targets).test(plan(list(targets), transfer="copy"))
    assert outcome["status"] == "incomplete"
    assert outcome["coverage_gaps"] == sorted(targets)
    assert "Reference workload did not call" in outcome["error"]
    assert outcome["executions"][0]["abi"] == {}
    assert not outcome["routes"] and "pairs" not in outcome
    assert outcome["still_python"]["png:Reader.undo_filter"]["calls"] == 18


@native
def test_fused_ordered_reduction_errors_and_binary64(tmp_path, monkeypatch):
    source = b"""
def scale(values):
    return [x * -1.25 for x in values]

def avg(values):
    if not len(values):
        raise ValueError("empty reading")
    total = 0.0
    for x in values:
        total += x
    return total / len(values)

def calc(values):
    return avg(scale(values))

def reciprocal(values):
    return 1.0 / values[0]
"""
    manifest = dict(sources=["mp_fold.py"])
    root = tmp_path / "fold"
    (tmp_path / "mp_fold.py").write_bytes(source)
    t, missed = emit(root, manifest, {"mp_fold.py": source})
    assert not missed
    compile_source(root)
    monkeypatch.syspath_prepend(str(tmp_path))
    import mp_fold

    original = mp_fold.calc
    inputs = itertools.product(
        [0.0, -0.0, 2.0, -1.5, math.inf, -math.inf, math.nan, 1e307], repeat=3
    )
    expected = [(list(v), observed(original(list(v)))) for v in inputs]
    with Router(root, plan(["mp_fold:calc", "mp_fold:reciprocal"])):
        for xs, result in expected:
            assert observed(mp_fold.calc(values=xs)) == result
        for xs, exc, message in [
            ([0.0], ZeroDivisionError, "float division by zero"),
            ([], IndexError, "list index out of range"),
        ]:
            with pytest.raises(exc, match=message):
                mp_fold.reciprocal(xs)
        with pytest.raises(ValueError, match="empty reading"):
            mp_fold.calc([])
        with pytest.raises(DomainError):
            mp_fold.calc([False])
    sys.modules.pop("mp_fold")


def test_candidates_and_ablations():
    graph = dict(
        nodes={
            x: dict(self_ns=n, inclusive_ns=n * 2, calls=1)
            for x, n in zip("abc", [100, 200, 20])
        },
        edges=[],
    )
    targets = {
        "a": dict(kind="map", chunkable=True),
        "b": dict(kind="map"),
        "c": dict(kind="pipeline", covers=["a", "b"]),
    }
    plans = alternatives(targets, graph)
    first = order(plans, targets, graph, [], "joint")[0]
    assert first["plan"]["members"] == ["c"]
    failures = [dict(first, status="error")]
    changed = order(plans, targets, graph, failures, "joint")
    assert changed[0]["plan"] != first["plan"]
    assert order(plans, targets, graph, failures, "fixed")[0] == first
    for wall, cpu, win in [(40, 40, True), (150, 40, False), (40, 99, False)]:
        s = summary(
            [
                dict(
                    original_ns=100,
                    candidate_ns=wall,
                    original_cpu_ns=100,
                    candidate_cpu_ns=cpu,
                )
            ]
            * 5
        )
        assert s["useful"] == win
        choice = choose([dict(first, status="compatible", summary=s)])
        assert (choice is not None) == win
        assert choose([dict(first, status="incompatible", summary=s)]) is None


def test_unsupported_sources_are_visible(tmp_path):
    source = b"""
def unknown(values):
    print(values)
    return 1.0

def divide(values):
    return [1.0/x for x in values]
"""
    _, targets, declined = generate({}, {"app.py": source})
    assert not targets and len(declined) == 2
    f = tmp_path / "app.py"
    f.write_bytes(source)
    info = tmp_path / "app.json"
    save(
        info,
        dict(
            schema="morphproof/application@1",
            sources=["app.py"],
            entry="app:unknown",
            effects="local",
        ),
    )
    inputs = tmp_path / "cases.json"
    save(inputs, [dict(id="a", args=[[0.0]]), dict(id="b", args=[[1.0]])])
    root = tmp_path / "run"
    result = migrate(info, inputs, root)
    assert result["decision"] == "original" and not result["generations"]
    assert migrate(info, inputs, root, resume=True) == result
    with pytest.raises(ValueError, match="retained"):
        accept(root, inputs, tmp_path / "eval")
    (root / "probe.json").write_text("[]")
    with pytest.raises(ValueError, match="Frozen"):
        migrate(info, inputs, root, resume=True)
