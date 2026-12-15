from html.parser import HTMLParser
import json
import shutil
import subprocess

import pytest

from morphproof.app.spec import save
from morphproof.workbench import render


class Report(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.scripts = []
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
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
