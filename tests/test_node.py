import json
import shutil
from pathlib import Path
import subprocess
import sys

import pytest

from morphproof.node import migrate, translate


NODE = Path(__file__).resolve().parents[1] / "examples" / "node"


@pytest.mark.parametrize("ext", [".mts", ".mjs"])
def test_only_total_map_module(ext):
    s = (NODE / ("sensor" + ext)).read_text()
    t = translate(s, ext)
    assert t["point"] == "intensity" and t["frame"] == "frame"
    for invalid in (
        s.replace("return ", "return\n"),
        s + "alert(1)",
        s.replace("Math.abs", "Math.sin"),
        s.replace("values.map(intensity)", "values.map(another)"),
        s.replace("* 2.5", "** 2.5"),
    ):
        with pytest.raises((ValueError, SyntaxError)):
            translate(invalid, ext)


@pytest.mark.skipif(
    not shutil.which("node")
    or not shutil.which("rustc")
    or sys.platform not in ("darwin", "linux"),
    reason="requires rustc and Node 24+ on macOS or Linux",
)
def test_node_recheck(tmp_path):
    if (
        int(
            subprocess.check_output(
                ["node", "-p", "process.versions.node.split('.')[0]"]
            )
        )
        < 24
    ):
        pytest.skip("Node 24+")
    d = tmp_path / "node"
    result = migrate(
        NODE / "sensor.mts", NODE / "probe.json", NODE / "challenge.json", d
    )
    assert result["status"] == result["rollback"] == "compatible"
    check = json.loads(subprocess.check_output(["node", "check.mjs"], cwd=d))
    assert check == dict(status="compatible", native_calls=2, rollback=True)
    assert [
        row["abi_calls"] for row in result["executions"] if row["side"] == "native"
    ] == [2] * 5
    challenge = d / "challenge.json"
    initial = challenge.read_bytes()
    challenge.write_bytes(initial + b" ")
    assert (
        subprocess.run(["node", "check.mjs"], cwd=d, capture_output=True).returncode
        != 0
    )
    challenge.write_bytes(initial)
    (d / "port.rs").write_text("changed")
    assert (
        subprocess.run(["node", "check.mjs"], cwd=d, capture_output=True).returncode
        != 0
    )
