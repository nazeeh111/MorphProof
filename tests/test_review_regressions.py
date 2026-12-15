"""Cases found by independent systems and language reviewers."""

from __future__ import annotations

import importlib
import math
import shutil

import pytest

from morphproof.app.bindings import Router
from morphproof.app.build import compile_source
from morphproof.app.challenge import difference, route_check
from morphproof.app.decision import alternatives
from morphproof.app.lower import emit, generate
from morphproof.app.survey import run


@pytest.mark.skipif(not shutil.which("rustc"), reason="needs rustc")
def test_negative_len_and_negative_byte_offsets(tmp_path, monkeypatch):
    data = b"""
def reflect(values):
    return -len(values) * 1.0

def delayed(stride, data, previous, output):
    for i in range(len(output)):
        output[i] = (data[i] + previous[i - stride]) & 255
"""
    file = tmp_path / "review_negative.py"
    file.write_bytes(data)
    targets, declined = emit(tmp_path / "native", {}, {file.name: data})
    assert len(targets) == 2 and not declined
    compile_source(tmp_path / "native")
    monkeypatch.syspath_prepend(str(tmp_path))
    mod = importlib.import_module(file.stem)
    config = dict(members=list(targets), transfer="borrow", state="none", batch=0)
    router = Router(tmp_path / "native", config)
    with router:
        assert math.copysign(1, mod.reflect([])) == 1.0
        row = bytearray([5, 7, 8])
        mod.delayed(1, row, b"abc", row)
        assert row == bytearray([104, 104, 106])
        assert router.enable() is router
        with pytest.raises(RuntimeError, match="already active"):
            Router(tmp_path / "native", config)
    assert not router.active


def test_no_double_booking_fused_stages():
    targets = {
        "app:stage": {"kind": "map", "chunkable": True},
        "app:outer": {"kind": "pipeline", "covers": ["app:stage"]},
    }
    graph = dict(
        nodes={key: dict(calls=3, self_ns=100) for key in targets},
        edges=[dict(caller="app:outer", callee="app:stage")],
    )
    assert all(len(p["members"]) == 1 for p in alternatives(targets, graph))


def test_no_state_rebinding():
    src = b"""
class S:
    def __init__(self):
        self.v = 0.0
    def update(self, xs):
        if len(xs) == 0:
            self = 0.0
        return self.v
"""
    _, accepted, rejected = generate({}, {"rebind.py": src})
    assert not accepted and "rebind" in rejected["rebind:S"]


def test_unrelated_success_cannot_mask_errors():
    k = "f:kernel"
    original = dict(nodes={k: dict(calls=1)})
    candidate = dict(
        routes={"native:" + k: 1, "crossings": 1},
        abi={k: 1},
        success_by_call=[{}, {}, {}],
        observations=[
            {"returns": True, "input_sha256": "a"},
            {"returns": True, "input_sha256": "b"},
            {"raises": {"type": "builtins.ValueError", "message": "bad"}},
        ],
    )
    with pytest.raises(ValueError, match="Too few"):
        route_check({k: dict(kind="map")}, original, dict(members=[k]), candidate)


def test_removed_child_remains_observable():
    m = dict(entry="review_pop:f", sources=["review_pop.py"], effects="pure")

    def call(extra):
        src = f"def f(x):\n    lost=x.pop()\n    {extra}\n    return x\n"
        return run(m, {"review_pop.py": src.encode()}, [dict(id="x", args=[[[1.0]]])])[
            "observations"
        ]

    assert difference(call("pass"), call("lost.clear()"))["field"] == "after"


def test_pending_writes_are_incomplete():
    m = dict(entry="review_open:f", sources=["review_open.py"], effects="local")
    src = b"""
sink=None
def f(x):
    global sink
    if sink is None:
        sink = open("buffered.txt","w")
    sink.write(str(x))
    return x
"""
    with pytest.raises(ValueError, match="after the final call"):
        run(m, {"review_open.py": src}, [dict(id="x", args=[1.0])])


def test_shrinking_identifies_the_same_subfield():
    a = [{"id": "example", "after": ["tuple", 1, [0, 1]]}]
    wrong = [{"id": "example", "after": ["tuple", 1, [0, 3]]}]
    other = [{"id": "example", "after": ["tuple", 1, [2, 1]]}]
    assert difference(a, wrong)["path"] != difference(a, other)["path"]
