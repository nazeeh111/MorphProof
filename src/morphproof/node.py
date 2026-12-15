"""An intentionally narrow Node-API path for pure Float64Array map pipelines."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
from time import perf_counter_ns

from .app.decision import summary
from .app.spec import digest, fields, loads, save


RUNTIME = Path(__file__).with_name("node_runtime")


def _arithmetic(node, param):
    if isinstance(node, ast.Name) and node.id == param:
        return "x"
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        try:
            f = float(node.value)
        except OverflowError:
            f = math.inf
        if math.isfinite(f):
            return repr(f) + "_f64"
    if isinstance(node, ast.BinOp) and type(node.op) in (
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Div,
    ):
        op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}[type(node.op)]
        return (
            f"({_arithmetic(node.left, param)} {op} {_arithmetic(node.right, param)})"
        )
    if isinstance(node, ast.UnaryOp) and type(node.op) in (ast.USub, ast.UAdd):
        arg = _arithmetic(node.operand, param)
        return f"(-{arg})" if isinstance(node.op, ast.USub) else arg
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "Math"
        and node.func.attr == "abs"
        and not node.keywords
        and len(node.args) == 1
    ):
        return f"({_arithmetic(node.args[0], param)}).abs()"
    raise ValueError(
        "Only binary64 arithmetic and Math.abs on the scalar parameter are supported"
    )


def translate(source, extension):
    if extension not in (".mjs", ".mts"):
        raise ValueError("Use .mjs or .mts")
    # Admit two complete declarations only. No line break after 'return' (ASI).
    number, vector = (
        (r"\s*:\s*number", r"\s*:\s*Float64Array") if extension == ".mts" else ("", "")
    )
    identifier = r"([A-Za-z_][A-Za-z0-9_]*)"
    signature = r"\s*export\s+function\s+" + identifier + r"\s*\(\s*" + identifier
    pattern = (
        signature
        + number
        + r"\s*\)"
        + number
        + r"\s*\{\s*return[ \t]+([A-Za-z0-9 .()+\-*/\t]+);\s*\}"
        + signature
        + vector
        + r"\s*\)"
        + vector
        + r"\s*\{\s*return[ \t]+"
        + identifier
        + r"\.map\(\s*"
        + identifier
        + r"\s*\);\s*\}\s*"
    )
    match = re.fullmatch(pattern, source)
    if match is None:
        raise ValueError(
            "Expected an exported scalar function followed by a Float64Array map"
        )
    point, x, expr, frame, values, receiver, callback = match.groups()
    if (
        receiver != values
        or point != callback
        or values == point
        or point == frame
        or set([point, x, frame, values])
        & {
            "Math",
            "Float64Array",
            "enable",
            "rollback",
            "nativeCalls",
            "active",
            "calls",
            "original",
            "require",
            "readFileSync",
            "createRequire",
            "createHash",
        }
    ):
        raise ValueError("Shadowed or mismatched JavaScript binding")
    if len(expr) > 1024 or re.search(r"//|/\*|\*\*|\+\+|--|0[xXbBoO]", expr):
        raise ValueError("Outside the arithmetic grammar")
    tree = ast.parse(expr.strip(), mode="eval")
    rust = _arithmetic(tree.body, x)
    return dict(point=point, frame=frame, expression=rust)


def workload(path):
    rows = loads(Path(path).read_bytes())
    if not isinstance(rows, list) or not 2 <= len(rows) <= 1000:
        raise ValueError("Expected a list of 2–1000 array calls")
    ids = set()
    total = 0
    for row in rows:
        fields(row, {"id", "values"}, {"repeat"})
        repeat = row.get("repeat", 1)
        if (
            type(row["id"]) is not str
            or not row["id"]
            or row["id"] in ids
            or type(repeat) is not int
            or not 1 <= repeat <= 1000000
            or type(row["values"]) is not list
        ):
            raise ValueError("Invalid workload call")
        ids.add(row["id"])
        for x in row["values"]:
            if type(x) is float and math.isfinite(x):
                continue
            if (
                isinstance(x, dict)
                and set(x) == {"$float"}
                and x["$float"] in ("nan", "+inf", "-inf")
            ):
                continue
            raise ValueError("Use JSON floats or tagged nonfinite values")
        total += repeat * len(row["values"])
    if not 0 < total <= 2_000_000:
        raise ValueError("Expected 1–2000000 items")
    return rows


def _child(out, side, work):
    start = perf_counter_ns()
    r = subprocess.run(
        ["node", "check.mjs", side, work],
        cwd=out,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    if r.returncode or r.stderr:
        raise RuntimeError(f"Node {side} failed: {r.stderr[:1600]}")
    record = loads(r.stdout)
    record["worker_ns"] = perf_counter_ns() - start
    return record


def _compare(out, name, seen):
    pairs = []
    executions = []
    expected = None
    for i in range(5):
        samples = {}
        for side in ("original", "native") if i % 2 == 0 else ("native", "original"):
            sample = _child(out, side, name)
            executions.append(dict(side=side, **sample))
            samples[side] = sample
            if expected is None:
                expected = sample["observations"]
                keys = {x["input"] for x in expected}
                if len(keys) < 2 or keys & seen:
                    raise ValueError("Repeated or overlapping Node workload")
                seen.update(keys)
            if (
                sample["observations"] != expected
                or not sample["rollback"]
                or sample["abi_calls"] != sample["native_calls"]
                or sample["native_calls"]
                != (0 if side == "original" else len(expected))
            ):
                save(
                    out / "mismatch.json",
                    dict(expected=expected, executions=executions),
                )
                raise ValueError("Node comparison failed. See mismatch.json")
        a, b = samples["original"], samples["native"]
        if (a["passes"], a["checksum"]) != (b["passes"], b["checksum"]):
            raise ValueError("Different benchmark work")
        pairs.append(
            dict(
                original_ns=a["elapsed_ns"],
                candidate_ns=b["elapsed_ns"],
                original_cpu_ns=a["cpu_ns"],
                candidate_cpu_ns=b["cpu_ns"],
            )
        )
    return dict(pairs=pairs, summary=summary(pairs), executions=executions)


def migrate(source, probe, challenge, destination):
    if (
        sys.platform not in ("darwin", "linux")
        or not shutil.which("node")
        or not shutil.which("rustc")
    ):
        raise ValueError("Node migration requires node and rustc on macOS or Linux")
    source = Path(source)
    data = source.read_bytes()
    parsed = translate(data.decode("utf-8"), source.suffix)
    out = Path(destination).resolve()
    out.mkdir(parents=True, exist_ok=False)
    module = "original" + source.suffix
    (out / module).write_bytes(data)
    save(out / "probe.json", workload(probe))
    rust = (
        (RUNTIME / "port.rs")
        .read_text()
        .replace("__EXPRESSION__", parsed["expression"])
    )
    (out / "port.rs").write_text(rust)
    adapter = (
        (RUNTIME / "adapter.mjs")
        .read_text()
        .replace("__SOURCE__", module)
        .replace("__FRAME__", parsed["frame"])
        .replace("__POINT__", parsed["point"])
    )
    (out / "adapter.mjs").write_text(adapter)
    shutil.copyfile(RUNTIME / "check.mjs", out / "check.mjs")
    flags = ["--edition=2021", "--crate-type=cdylib", "-O"]
    if sys.platform == "darwin":
        flags += ["-Clink-arg=-undefined", "-Clink-arg=dynamic_lookup"]
    start = perf_counter_ns()
    build = subprocess.run(
        ["rustc", *flags, "port.rs", "-o", "region.node"],
        cwd=out,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    meta = dict(
        parsed,
        source=module,
        flags=flags,
        compile_ns=perf_counter_ns() - start,
        node=subprocess.check_output(["node", "-v"], text=True).strip(),
        rustc=subprocess.check_output(["rustc", "-V"], text=True).strip(),
        diagnostics=build.stderr,
    )
    if build.returncode:
        save(out / "build.json", meta)
        raise RuntimeError(build.stderr[:1600])

    def identities():
        return {
            k: digest((out / k).read_bytes())
            for k in (
                module,
                "port.rs",
                "adapter.mjs",
                "check.mjs",
                "region.node",
                "probe.json",
            )
        }

    meta["sha256"] = identities()
    save(out / "build.json", meta)
    seen = set()
    development = _compare(out, "probe.json", seen)
    save(out / "development.json", development)
    save(
        out / "freeze.json",
        dict(sha256=meta["sha256"], useful=development["summary"]["useful"]),
    )
    save(out / "challenge.json", workload(challenge))
    challenge_hash = digest((out / "challenge.json").read_bytes())
    final = _compare(out, "challenge.json", seen)
    if (
        identities() != meta["sha256"]
        or digest((out / "challenge.json").read_bytes()) != challenge_hash
        or source.read_bytes() != data
        or workload(probe) != loads((out / "probe.json").read_bytes())
        or workload(challenge) != loads((out / "challenge.json").read_bytes())
        or loads((out / "build.json").read_bytes()) != meta
    ):
        raise ValueError("Changed Node build")
    useful = development["summary"]["useful"] and final["summary"]["useful"]
    final.update(
        status="compatible",
        decision="candidate" if useful else "original",
        rollback="compatible",
        challenge_sha256=challenge_hash,
        original_exports=[parsed["point"]]
        if useful
        else [parsed["point"], parsed["frame"]],
    )
    save(out / "result.json", final)
    return final


def configure(commands):
    command = commands.add_parser(
        "node", help="Compare a pure JavaScript or TypeScript Float64Array map"
    )
    command.add_argument("source", type=Path)
    command.add_argument("--workload", type=Path, required=True)
    command.add_argument("--challenge", type=Path, required=True)
    command.add_argument("-o", "--output", type=Path, required=True)

    def execute(args):
        result = migrate(args.source, args.workload, args.challenge, args.output)
        print(
            json.dumps(
                {k: v for k, v in result.items() if k not in ("pairs", "executions")},
                indent=2,
            )
        )
        return 0

    command.set_defaults(execute=execute)
