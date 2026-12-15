"""The v2 application supports honest keep decisions as well as releases."""

import json
from pathlib import Path

import pytest

from morphproof.app.spec import application, cases
from morphproof.app.lower import generate


def test_all_example_inputs_are_readable():
    root = Path(__file__).resolve().parents[1] / "examples"
    for folder in ("png", "array", "telemetry", "qr"):
        path = root / folder
        m, files, _ = application(path / "application.json")
        _, targets, reasons = generate(m, files)
        assert not reasons and targets.keys() == m["regions"].keys()
        assert cases(path / "probe.json") != cases(path / "challenge.json")


def test_bad_dependency_cannot_preload(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text(
        json.dumps(
            {
                "schema": "morphproof/application@1",
                "entry": "m:f",
                "sources": ["m.py"],
                "effects": "pure",
                "dependencies": ["custom_module"],
            }
        )
    )
    with pytest.raises(ValueError, match="dependency"):
        application(p)


def test_legacy_transform_stays_callable():
    import morphproof
    import morphproof.app
    assert callable(morphproof.transform)
    assert callable(morphproof.app.migrate)
