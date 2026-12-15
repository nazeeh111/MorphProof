"""Independent review cases from the second engineering and evidence review."""

import shutil
from pathlib import Path

import pytest

from morphproof.app.build import compile_source
from morphproof.app.challenge import difference
from morphproof.app.lower import emit, generate
from morphproof.app.routing import check_transfer
from morphproof.app.spec import application
from morphproof.app.survey import run


ROOT = Path(__file__).resolve().parents[1] / "examples" / "telemetry"


@pytest.mark.parametrize(
    "prefix",
    [
        "if True:\n    from builtins import min as max",
        "try:\n    import operator as max\nexcept ImportError:\n    pass",
        "match 1:\n    case max: pass",
        "match {}:\n    case {**max}: pass",
        "try:\n    pass\nexcept TypeError as max:\n    pass",
        "if True:\n    from builtins import *",
    ],
)
def test_compound_statement_binding_shadows_builtin(prefix):
    source = (
        prefix
        + """

def f(xs):
    a = xs[0]
    for x in xs[1:]:
        a = max(a, x)
    return a
"""
    )
    targets, declines = generate(
        dict(regions={"m:f": "int-reduce"}), {"m.py": source.encode()}
    )[1:]
    assert not targets and "m" in declines


def test_static_alias_can_change_composed_stream():
    m, files, _ = application(ROOT / "fused.json")
    files["meter.py"] = (
        b"if True:\n    from operator import neg as abs\n" + files["meter.py"]
    )
    _, targets, declines = generate(m, files)
    assert not targets and "Shadowed builtin" in declines["meter"]


@pytest.mark.skipif(not shutil.which("rustc"), reason="needs rustc")
def test_unrelated_instance_cannot_supply_live_state_evidence(tmp_path):
    source = b"""
class Meter:
    def __init__(self):
        self.level = 0.0
    def update(self, values):
        for v in values:
            self.level += v
        return self.level

meters = {"selected": Meter(), "other": Meter()}
def send(values):
    meters["other"].level += 1.0
    return meters["selected"].update(values)
"""
    key = "example:Meter"
    m = dict(
        sources=["example.py"],
        entry="example:send",
        effects="pure",
        regions={key: "state"},
        state={
            "example:meters": {
                "class": "Meter",
                "fields": ["level"],
                "max_instances": 2,
            }
        },
    )
    f = {"example.py": source}
    d = tmp_path / "candidate"
    targets, declined = emit(d, m, f)
    assert targets and not declined
    compile_source(d)
    plan = dict(members=[key], state="resident", transfer="pack", batch=0)
    for value in (0.0, 1.0):
        rows = [
            dict(id="first", args=[[value]]),
            dict(id="second", args=[[value, 0.0]]),
        ] * 3
        a = run(m, f, rows, "rollback")
        b = run(m, f, rows, "rollback", candidate=str(d), plan=plan, rollback=[2, 4])
        assert difference(a["observations"], b["observations"]) is None
        events = [batch[0] for batch in b["receivers_by_call"]]
        assert [e["native"] for e in events] == [True, True, False, False, True, True]
        assert all(e["identity"] == "1" and e["target"] == key for e in events)
        assert len({row[key]["2"] for row in b["live_by_call"]}) == 6
        if value == 0.0:
            with pytest.raises(ValueError, match="changing instance"):
                check_transfer(targets, plan, a, b, 2)
        else:
            check_transfer(targets, plan, a, b, 2)
            b["receivers_by_call"][0][0]["identity"] = "2"
            with pytest.raises(ValueError, match="receiver"):
                check_transfer(targets, plan, a, b, 2)
