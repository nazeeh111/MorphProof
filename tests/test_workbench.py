from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from morphproof.app.spec import save, digest
from morphproof.workbench import render


class Report(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tabs = []
        self.ids = []
        self.scripts = []
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "data-view" in attrs:
            self.tabs.append(attrs["data-view"])
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "script":
            assert "src" not in attrs
            self.in_script = True
            self.scripts.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_script:
            self.scripts[-1] += data


def test_portable_evidence_is_data(tmp_path):
    (tmp_path / "edit").mkdir()
    source = '</script><script>throw Error("source must stay inert")</script>'
    for file in ("port.rs", "bindings.py"):
        (tmp_path / "edit" / file).write_text(source)
    for file in ("application", "study", "survey", "plans"):
        save(tmp_path / (file + ".json"), {"payload": source})
    html = render(tmp_path).read_text()
    report = Report()
    report.feed(html)
    assert len(report.ids) == len(set(report.ids))
    assert set(
        ["comparison", "graph", "source", "editor", "download", "details"]
    ) <= set(report.ids)
    assert len(report.scripts) == 2
    assert json.loads(report.scripts[0])["sources"]["port.rs"] == source
    assert source not in html and "innerHTML" not in html
    if shutil.which("node"):
        subprocess.run(
            ["node", "--check", "-"], input=report.scripts[1], text=True, check=True
        )
    save(tmp_path / "freeze.json", {"study_sha256": "wrong"})
    with pytest.raises(ValueError, match="different study"):
        render(tmp_path, tmp_path)


def actions(path):
    if not shutil.which("node"):
        pytest.skip("needs Node")
    report = Report()
    report.feed(path.read_text(encoding="utf-8"))
    payload = dict(
        ids=report.ids,
        source=report.scripts[1],
        data=json.loads(report.scripts[0]),
        tabs=report.tabs,
    )
    subprocess.run(
        ["node", str(Path(__file__).with_name("workbench-actions.mjs"))],
        input=json.dumps(payload),
        text=True,
        check=True,
    )


def test_local_controls_and_stale_edits(tmp_path):
    edit = tmp_path / "edit"
    edit.mkdir()
    for file in ("port.rs", "bindings.py"):
        (edit / file).write_text("source")
    save(tmp_path / "application.json", {"entry": "x:entry"})
    save(tmp_path / "survey.json", {"observations": [{}, {}], "graph": {"edges": []}})
    save(tmp_path / "plans.json", [])
    study = dict(
        strategy="joint",
        application_sha256="0" * 64,
        decision="original",
        generations=[],
        reason="Keep original",
        declined={},
        python="3.12",
        arch="arm64",
    )
    save(tmp_path / "study.json", study)
    actions(render(tmp_path))
    trial = dict(
        status="compatible",
        id="p",
        summary=dict(speedup=2.1, cpu_speedup=1.7, paired_wins=4),
        plan=dict(
            members=["x:entry"],
            state="none",
            batch=0,
            transfer="pack",
            min_native_items=8,
        ),
        pairs=[
            dict(
                original_ns=110,
                candidate_ns=50,
                original_cpu_ns=120,
                candidate_cpu_ns=70,
            )
        ]
        * 5,
        metrics={
            "calls": [dict(id="short", original_ns=5, candidate_ns=9, speedup=0.5)]
        },
        routes={
            "native:x:entry": 2,
            "retained:x:entry": 1,
            "copied_bytes": 8,
            "crossings": 2,
            "marshal_ns": 2,
            "ffi_and_rust_ns": 8,
        },
        retained_requests=["short"],
        violations=[dict(rule="max_request_slowdown", id="short")],
    )
    study["generations"] = [
        dict(index=1, status="build_failed", attempts=[], error="diagnostic"),
        dict(
            index=2,
            inputs={name: digest(b"source") for name in ("port.rs", "bindings.py")},
            attempts=[trial],
        ),
    ]
    save(tmp_path / "study.json", study)
    actions(render(tmp_path))
    (edit / "port.rs").write_text("changed")
    output = render(tmp_path)
    report = Report()
    report.feed(output.read_text())
    assert json.loads(report.scripts[0])["implementation_changed"] == ["port.rs"]
    actions(output)
