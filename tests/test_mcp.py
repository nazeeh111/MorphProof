import json
import subprocess
import sys

import pytest

from morphproof.app.spec import save
from morphproof.app.study import migrate
from morphproof.mcp import Session


@pytest.fixture
def study(tmp_path):
    a = tmp_path / "application.json"
    p = tmp_path / "probe.json"
    (tmp_path / "m.py").write_text("def score(x):\n    return x[0]\n")
    save(
        a,
        dict(
            schema="morphproof/application@1",
            entry="m:score",
            effects="pure",
            sources=["m.py"],
        ),
    )
    save(p, [dict(id="a", args=[[1.0]]), dict(id="b", args=[[2.0]])])
    out = tmp_path / "results"
    migrate(a, p, out, strategy="original")
    return out


def test_stdio_roundtrip(study):
    calls = [
        (
            "initialize",
            dict(
                protocolVersion="2025-06-18",
                capabilities={},
                clientInfo=dict(name="test", version="1"),
            ),
        ),
        ("notifications/initialized", {}),
        ("tools/list", {}),
        ("tools/call", dict(name="source", arguments={"file": "port.rs"})),
        ("tools/call", dict(name="source", arguments={"file": "../probe.json"})),
        ("tools/call", dict(name="write_source", arguments={})),
    ]
    lines = []
    for i, (method, params) in enumerate(calls):
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if i != 1:
            msg["id"] = i
        lines.append(json.dumps(msg))
    output = subprocess.check_output(
        [sys.executable, "-m", "morphproof", "mcp", str(study)],
        input="\n".join(lines) + "\n",
        text=True,
    )
    replies = [json.loads(line) for line in output.splitlines()]
    assert [r["id"] for r in replies] == [0, 2, 3, 4, 5]
    assert {t["name"] for t in replies[1]["result"]["tools"]} == {
        "study",
        "source",
        "evidence",
    }
    assert not replies[2]["result"]["isError"]
    assert all(r["result"]["isError"] for r in replies[-2:])


def test_mcp_respects_edits(study):
    s = Session(study, editable=True)
    p = s.call("source", dict(file="port.rs"))
    new = dict(file="port.rs", sha256=p["sha256"], text=p["text"] + "// repair\n")
    result = s.call("write_source", new)
    assert result["verified"] is False
    with pytest.raises(ValueError, match="conflict"):
        s.call("write_source", new)
    assert s.call("source", dict(file="port.rs"))["text"] == new["text"]
    with pytest.raises(ValueError, match="disabled"):
        s.call("test_edits", {})
