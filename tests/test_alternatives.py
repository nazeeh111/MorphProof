"""Independent equivalent, changed, invalid and unreachable library comparisons."""

from pathlib import Path
import json

import pytest

from morphproof.app import compare, migrate
from morphproof.app.comparison import compare_workload
from morphproof.app.spec import save
from morphproof.workbench import render


def project(tmp):
    (tmp / "core.py").write_text(
        "def apply(values):\n    return [x*2.0 for x in values]\n"
    )
    save(
        tmp / "application.json",
        dict(
            schema="morphproof/application@1",
            sources=["core.py"],
            entry="core:apply",
            effects="pure",
        ),
    )
    save(
        tmp / "calls.json",
        [
            dict(id="one", args=[[1.0, -0.0]]),
            dict(id="two", args=[], kwargs={"values": [1.5]}),
        ],
    )
    study = tmp / "study"
    migrate(tmp / "application.json", tmp / "calls.json", study, strategy="original")
    return study


def test_development_baseline_is_advisory(tmp_path):
    study = project(tmp_path)
    before = (study / "study.json").read_bytes()
    path = tmp_path / "other.py"
    path.write_text("def apply(values): return [x+x for x in values]\n")
    output = tmp_path / "comparison"
    data = compare(study, path, output)
    assert data["purpose"] == "development" and data["status"] == "compatible"
    assert len(data["executions"]) == 14 and len(data["pairs"]) == 5
    assert data["roles"]["original"] == "original application"
    assert data["roles"]["candidate"] == "alternative module"
    assert (
        data["executions"][4]["side"] == "original"
        and data["executions"][6]["side"] == "candidate"
    )
    assert (study / "study.json").read_bytes() == before
    assert not (study / "exposures.json").exists()
    assert "Alternative module" in render(study, comparison=output).read_text()
    (output / "alternative.py").write_text("changed")
    with pytest.raises(ValueError, match="different|changed"):
        render(study, comparison=output)
    path.write_text("def apply(values): return [x*2.0 + 0.0 for x in values]\n")
    failure = compare(study, path, tmp_path / "mismatch")
    assert failure["status"] == "incompatible" and failure["failed_side"] == "candidate"
    assert (
        failure["mismatch"]["id"] == "one" and failure["mismatch"]["field"] == "after"
    )
    assert not failure["pairs"] and len(failure["executions"]) == 2
    with pytest.raises(ValueError, match="dependency"):
        compare(study, path, tmp_path / "bad", preload=["custom.module"])
    assert not (tmp_path / "bad").exists()
    report = json.loads((tmp_path / "mismatch/comparison.json").read_bytes())
    assert report == failure


def test_no_obscured_fallback(monkeypatch):
    from morphproof.app.challenge import Challenge

    key = "original:fn"
    target = {key: dict(kind="map")}
    rows = [dict(id="i", args=[[]]), dict(id="j", args=[[1.0]])]
    reference = [dict(id=r["id"], returns=True, input_sha256=r["id"]) for r in rows]
    tester = Challenge(
        dict(entry=key),
        {"original.py": b""},
        rows,
        dict(observations=reference, graph={"nodes": {key: dict(calls=2)}}),
        Path("."),
        target,
    )

    def invoke(self, plan, mode, ledger):
        ledger.append(dict(mode=mode))
        return dict(observations=reference, abi={}, routes={})

    monkeypatch.setattr(Challenge, "call", invoke)
    data = compare_workload(tester, dict(members=[key]), b"alternate")
    assert data["status"] == "error" and "ABI" in data["error"]
    assert not data["pairs"]
