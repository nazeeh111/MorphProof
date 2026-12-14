"""Real workloads, invalid acceptance inputs and observable postconditions."""

import json
from pathlib import Path

import pytest

from morphproof.app import survey
from morphproof.app.profile import cuts
from morphproof.app.spec import application, arguments, cases, observed
from morphproof.app.survey import run, validate_reference

PNG = Path(__file__).resolve().parents[1] / "examples" / "png"


def test_png_workload(tmp_path):
    report = survey(PNG / "application.json", PNG / "probe.json", tmp_path)
    assert report["distinct_returns"] == 2
    graph = report["graph"]
    for name in ("up", "average", "sub", "paeth"):
        assert graph["nodes"]["png:undo_filter_" + name]["calls"] == 42
    assert report["traced_peak_bytes"] > 0
    assert all(m["wire_bytes"] > 0 for m in report["measurements"])
    assert json.loads((tmp_path / "survey.json").read_text()) == report
    with pytest.raises(ValueError, match="fresh"):
        survey(PNG / "application.json", PNG / "probe.json", tmp_path)


def test_connected_only_and_accounting():
    graph = {
        "nodes": {x: {"self_ns": 2} for x in "abc"},
        "edges": [
            {
                "caller": "a",
                "callee": "b",
                "calls": 3,
                "argument_bytes": 4,
                "result_bytes": 1,
                "unknown_objects": 2,
            }
        ],
    }
    choices = cuts(graph)
    pair = choices[0]
    assert pair["members"] == ["a", "b"]
    assert pair["internal_bytes"] == 5 and pair["internal_calls"] == 3
    assert pair["unknown_crossing_objects"] == 0
    assert sum(r["crossing_calls"] for r in choices) == 6
    assert len(choices) == 4


def test_graph_and_materialization():
    args, kwargs = arguments(
        {
            "args": [{"$bytearray": "AA=="}, {"$alias": 0}],
            "kwargs": {"values": {"$alias": 0}},
        }
    )
    assert args[0] is args[1] is kwargs["values"]
    assert observed(args) != observed([args[0], bytearray([0])])
    assert observed([0.0]) != observed([-0.0])
    assert observed({"a": 1, "b": 2}) != observed({"b": 2, "a": 1})
    assert observed([False]) != observed([0])
    assert observed(float("nan")) == observed(-float("nan"))
    assert observed((1,)) != observed([1])
    owners = []
    original = observed(args, owners)
    args[:] = [bytearray([0])] * 2
    assert original != observed(args, owners)
    with pytest.raises(ValueError, match="earlier"):
        arguments({"args": [{"$alias": False}]})


def invoke(source, effects="local", row=None):
    manifest = {"sources": ["sample.py"], "entry": "sample:f", "effects": effects}
    rows = [row or {"id": "a", "args": [[1]]}]
    return run(manifest, {"sample.py": source.encode()}, rows)["observations"][0]


def test_mutation_alias_and_effects_even_on_exception():
    source = """
import sys
def f(x):
    print("one")
    x.append(3)
    with open("run.txt", "w") as sink:
        sink.write("written")
    print("two", file=sys.stderr)
    raise ValueError("bad")
"""
    obs = invoke(source)
    assert obs["effects"]["files"][0][0] == "run.txt"
    assert obs["effects"]["events"] == [
        ["stdout", "one"],
        ["stdout", "\n"],
        ["open", "run.txt"],
        ["stderr", "two"],
        ["stderr", "\n"],
    ]
    assert obs["raises"] == {"type": "builtins.ValueError", "message": "bad"}
    assert obs["after"] != invoke(source.replace("x.append(3)", "pass"))["after"]
    assert (
        invoke("def f(x): return x")["after"]
        != invoke("def f(x): return x[:]")["after"]
    )
    with pytest.raises(RuntimeError, match="undeclared"):
        invoke(source, "pure")


def test_effects_and_errors_cannot_silently_pass(tmp_path):
    target = tmp_path / "sentinel"
    with pytest.raises(RuntimeError, match="Refused external effects"):
        invoke(f"def f(x):\n try: open({str(target)!r}, 'w')\n except OSError: pass")
    assert not target.exists()
    with pytest.raises(RuntimeError, match="missing a required argument"):
        invoke("def f(x, y): pass")
    with pytest.raises(RuntimeError, match="Unobservable object"):
        invoke("def f(x): return object()")
    failed = invoke("def f(x): raise ValueError('bad')")
    with pytest.raises(ValueError, match="unexpected"):
        validate_reference([{"id": "a"}], [failed])
    with pytest.raises(ValueError, match="distinct"):
        validate_reference([{"id": "a", "raises": failed["raises"]}], [failed])
    passed = invoke("def f(x): return 1")
    with pytest.raises(ValueError, match="distinct"):
        validate_reference([{"id": "a"}, {"id": "b"}], [passed, dict(passed, id="b")])


def test_reject_conflicting_or_missing_inputs(tmp_path):
    p = tmp_path / "test.json"
    p.write_text('[{"id":"a","args":[],"args":[1]}]')
    with pytest.raises(ValueError, match="duplicate"):
        cases(p)
    p.write_text('[{"id":"a","args":[]},{"id":"a","args":[0]}]')
    with pytest.raises(ValueError, match="unique"):
        cases(p)
    data = json.loads((PNG / "application.json").read_bytes())
    p.write_text(json.dumps(dict(data, sources=["../png.py"])))
    with pytest.raises(ValueError, match="relative"):
        application(p)
    p.write_text(json.dumps(dict(data, rtol=1)))
    with pytest.raises(ValueError, match="Expected object"):
        application(p)


def test_numpy_views_and_float_bits():
    np = pytest.importorskip("numpy")
    a = np.array([2.0, -0.0, float("inf"), float("nan")])
    assert observed(a) == observed(a.copy())
    assert observed(a) != observed(np.abs(a))
    assert observed([a, a[1:]]) != observed([a, a[1:].copy()])
    assert observed([a, a]) != observed([a, a[:]])
