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


@pytest.mark.parametrize("ext", [".mjs", ".mts"])
def test_fuses_only_total_declared_callbacks(ext):
    source = (NODE / ("cascade" + ext)).read_text()
    spec = translate(source, ext)
    assert spec["points"] == spec["stages"] == ["calibrate", "magnitude", "energy"]
    assert spec["expression"].count("let x = ") == 3
    reordered = translate(
        source.replace(".map(calibrate)", ".map(energy).map(calibrate)"), ext
    )
    assert reordered["stages"] == ["energy", "calibrate", "magnitude", "energy"]
    for bad in (
        source.replace("map(magnitude)", "map(Math.abs)"),
        source.replace("map(magnitude)", "map(other)"),
        source.replace(".map(energy)", ""),
        source.replace(".map(energy)", ".map(energy)" * 7),
        source.replace("Math.abs(x)", "Math.random()"),
        source.replace("energy", "enableForComparison"),
        source.replace("return x * x;", "return\nx * x;"),
    ):
        with pytest.raises((ValueError, SyntaxError)):
            translate(bad, ext)


@pytest.mark.skipif(
    not shutil.which("node")
    or not shutil.which("rustc")
    or sys.platform not in ("darwin", "linux"),
    reason="requires rustc and Node 24+ on macOS or Linux",
)
@pytest.mark.parametrize("source", ["sensor.mts", "cascade.mjs"])
def test_node_recheck(tmp_path, source):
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
    result = migrate(NODE / source, NODE / "probe.json", NODE / "challenge.json", d)
    assert result["status"] == result["rollback"] == "compatible"
    if sys.platform == "darwin":
        meta = json.loads((d / "build.json").read_bytes())
        assert "-Cstrip=debuginfo" in meta["flags"]
        assert (str(Path.home()) + "/").encode() not in (d / "region.node").read_bytes()
    check = json.loads(subprocess.check_output(["node", "check.mjs"], cwd=d))
    assert check == dict(status="compatible", native_calls=2, rollback=True)
    assert [
        row["abi_calls"] for row in result["executions"] if row["side"] == "native"
    ] == [2] * 5
    subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import * as api from './adapter.mjs'
import * as assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const result=JSON.parse(readFileSync('./result.json'))
const x=new Float64Array([-0,0.125,3,5,-1]).subarray(1,4)
const expected=api.frame(x)
if (result.decision==='candidate') api.enable()
else assert.throws(()=>api.enable(),/retained/)
api.enableForComparison()
assert.deepEqual(api.frame(x),expected)
assert.equal(api.nativeCalls(),1)
assert.throws(()=>api.frame(new Float32Array([1])),TypeError)
api.rollback()
assert.deepEqual(api.frame(x),expected)
assert.equal(api.nativeCalls(),1)
for (const name of result.original_exports) assert.equal(typeof api[name],'function')
""",
        ],
        cwd=d,
        check=True,
    )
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
