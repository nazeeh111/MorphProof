"""Exercise the same benchmark adapter that the CI panel calls."""

from runpy import run_path
from pathlib import Path

import pytest


PANEL = run_path(str(Path(__file__).resolve().parents[1] / "experiments" / "panel.py"))
PRELOADS = {
    "subarray": ["numpy"],
    "array": ["numpy"],
    "telemetry": ["numpy", "scipy.signal"],
    "png": ["PIL.Image", "PIL.PngImagePlugin"],
}


@pytest.mark.parametrize("name", list(PRELOADS))
def test_comparison_calls_each_library_with_its_own_dependencies(name, monkeypatch):
    api = PANEL["alternative"]
    m = dict(entry="app:entry", sources=["app.py"])
    files = {"app.py": b"original"}
    events = []
    rows = [{"id": "one"}, {"id": "two"}]

    def fake(manifest, sources, inputs, mode):
        assert inputs == rows and mode == "time"
        if sources == files:
            events.append("original")
            assert manifest == m
        else:
            events.append("alternative")
            assert manifest == dict(m, dependencies=PRELOADS[name])
            assert (
                sources["app.py"]
                == (
                    PANEL["BASE"] / "experiments" / "alternatives" / (name + ".py")
                ).read_bytes()
            )
        return dict(
            observations=rows,
            elapsed_ns=[100, 300],
            cpu_ns=[90, 220],
            peak_rss_bytes=30,
            wall_ns=2000,
            load_ns=130,
            attach_ns=12,
        )

    monkeypatch.setitem(api.__globals__, "run", fake)
    result = api(name, m, files, rows, dict(observations=rows))
    assert result["status"] == "compatible" and result["summary"]["trials"] == 5
    assert events == ["original", "alternative", "alternative", "original"] * 2 + [
        "original",
        "alternative",
    ]
    assert files == {"app.py": b"original"} and "dependencies" not in m


def test_failed_library_worker_is_charged(monkeypatch):
    api = PANEL["alternative"]

    def timeout(*a):
        raise RuntimeError("worker timeout")

    monkeypatch.setitem(api.__globals__, "run", timeout)
    result = api("array", dict(entry="app:report"), {"app.py": b"x"}, [{}], {})
    assert result["status"] == "error" and result["executions"][0]["wall_ns"] > 0
    assert result["executions"][0]["planned_calls"] == 1
