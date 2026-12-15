"""Build a standalone Rust cdylib from a captured source, without Cargo dependencies."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from .spec import digest, save


def library_name():
    extension = (
        "dll"
        if sys.platform == "win32"
        else "dylib"
        if sys.platform == "darwin"
        else "so"
    )
    return f"regions.{extension}"


def rustfmt(source):
    # Emit readable indentation even on systems with only the minimal toolchain.
    lines, indent = [], 0
    for raw in source.splitlines():
        line = raw.strip()
        if line.startswith("}"):
            indent = max(indent - 1, 0)
        lines.append(("    " * indent + line) if line else "")
        if line.endswith("{"):
            indent += 1
    source = "\n".join(lines) + "\n"
    executable = shutil.which("rustfmt")
    if not executable:
        return source
    result = subprocess.run(
        [executable, "--edition", "2021"],
        input=source,
        text=True,
        capture_output=True,
        timeout=15,
        check=False,
    )
    return result.stdout if result.returncode == 0 else source


def compile_source(directory):
    start = perf_counter_ns()
    source = directory / "port.rs"
    data = source.read_bytes()
    if source.is_symlink():
        raise ValueError("Use a regular port.rs")
    compiler = shutil.which("rustc")
    if not compiler:
        raise RuntimeError("Install rustc to build this application")
    try:
        version = subprocess.check_output(
            [compiler, "-Vv"], timeout=15, text=True, stderr=subprocess.STDOUT
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            "rustc could not start. Check rustc -Vv.\n" + exc.output[-1500:]
        ) from exc
    options = [
        "--crate-type",
        "cdylib",
        "--edition",
        "2021",
        "-C",
        "opt-level=3",
        "-C",
        "overflow-checks=on",
        "-C",
        "panic=unwind",
        "--error-format=json",
    ]
    if sys.platform == "darwin":
        # Apple's linker can retain absolute Rust toolchain paths in
        # debug records even for an optimized cdylib.
        options.append("-Cstrip=debuginfo")
    with TemporaryDirectory(prefix="morphproof-rust-") as tmp:
        root = Path(tmp)
        (root / "port.rs").write_bytes(data)
        name = library_name()
        result = subprocess.run(
            [compiler, "port.rs", *options, "-o", name],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=180,
        )
        diagnostics = []
        for line in result.stderr.splitlines():
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                diagnostics.append(line)
            else:
                diagnostics.append(msg.get("rendered") or msg.get("message", line))
        receipt = dict(
            rustc=version,
            flags=options,
            source_sha256=digest(data),
            diagnostics=diagnostics,
            exit_code=result.returncode,
            elapsed_ns=perf_counter_ns() - start,
        )
        if result.returncode:
            save(directory / "build.json", receipt)
            raise RuntimeError("Rust build failed\n" + "\n".join(diagnostics)[:2500])
        artifact = (root / name).read_bytes()
    if source.read_bytes() != data:
        raise ValueError("Edited during compilation")
    # Never load an old library after a failed build. Each attempt owns its directory.
    with (directory / name).open("xb") as f:
        f.write(artifact)
    receipt.update(library=name, library_sha256=digest(artifact))
    save(directory / "build.json", receipt)
    return receipt
