"""Export an opt-in local overlay. Ship source and offline checks alongside the build."""

from __future__ import annotations

from pathlib import Path
import shutil

from .decision import summary, violations
from .spec import canonical, digest, save
from .study import _hashes, _read, OUTPUTS, selected_build


BOOTSTRAP = '''"""Use original modules normally. Call enable() at a quiescent point."""
import hashlib
import json
from pathlib import Path
from .bindings import Router

ROOT = Path(__file__).resolve().parent
_router = None


def enable():
    global _router
    manifest = json.loads((ROOT / "release.json").read_bytes())
    for name, expected in manifest["files"].items():
        path = ROOT.parent / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"{name} changed. Run a new comparison before enabling.")
    if _router is None:
        _router = Router(ROOT, manifest["plan"])
    return _router.enable()
'''

REPLAY = '''"""Replay the checked input set and exercise both state transfers offline."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
delivery = root / "mp_release"
sys.path.insert(0, str(delivery/"runtime"))
from morphproof.app.spec import application, cases, canonical, digest
from morphproof.app.survey import run
from morphproof.app.routing import check_requests, check_transfer

def check():
    manifest, files, key = application(root/"application.json")
    info = json.loads((delivery/"release.json").read_bytes())
    if key != info["application_sha256"]:
        raise ValueError("Application changed")
    for name, sha in info["files"].items():
        if digest((root/name).read_bytes()) != sha:
            raise ValueError(f"Changed file {name}")
    rows = cases(delivery/"workload.json")
    options = dict(candidate=str(delivery), plan=info["plan"])
    targets = json.loads((delivery/"regions.json").read_bytes())["targets"]
    baseline = run(manifest,files,rows,"profile")
    expected = digest(canonical(baseline["observations"]))
    if expected != info["observations_sha256"]:
        raise ValueError("Reference drift")
    candidate = run(manifest,files,rows,"profile",**options)
    if canonical(candidate["observations"]) != canonical(baseline["observations"]):
        raise ValueError("Native mismatch")
    if candidate["abi"] != info["abi"]:
        raise ValueError("Native route drift")
    kept = check_requests(targets, baseline["graph"], info["plan"], candidate)
    if kept != info["retained_requests"]:
        raise ValueError("Retained application requests changed")
    a = run(manifest,files,rows*3,"rollback")
    b = run(manifest,files,rows*3,"rollback",rollback=[len(rows),len(rows)*2],**options)
    if canonical(a["observations"]) != canonical(b["observations"]):
        raise ValueError("Rollback mismatch")
    check_transfer(targets, info["plan"], a, b, len(rows))
    before = b["native_by_call"][len(rows)-1]
    if before != info["abi"]:
        raise ValueError("First leg differs from accepted native route")
    print(json.dumps({"status":"compatible","cases":len(rows),"abi":before,
                      "rollback":"compatible","sequence_calls":len(rows)*3}))

if __name__ == "__main__":
    check()
'''


def package(output, evaluation, destination):
    root, check, dest = (Path(p).resolve() for p in (output, evaluation, destination))
    state, manifest, files, directory, winner = selected_build(root)
    report = _read(check / "acceptance.json")
    exposure = report.get("exposure")
    history = _read(root / "exposures.json")
    if (
        type(exposure) is not int
        or not 1 <= exposure <= len(history)
        or history[exposure - 1].get("purpose") != "first-use"
        or history[exposure - 1].get("receipt")
        != digest((check / "acceptance.json").read_bytes())
    ):
        raise ValueError("Not the original first-use acceptance receipt")
    if (
        report.get("status") != "compatible"
        or report.get("rollback") != "compatible"
        or report.get("decision") != "candidate"
        or report.get("plan") != winner["plan"]
        or report.get("summary") != summary(report["pairs"])
        or not report["summary"]["useful"]
        or report.get("violations")
        or violations(
            manifest.get("performance", {}), report["summary"], report["metrics"]
        )
        or len(report["executions"]) != 14
        or len(report["pairs"]) != 5
    ):
        raise ValueError(
            "Export requires a complete, compatible acceptance run with measured improvement"
        )
    if report["inputs"] != _hashes(
        check, ["freeze.json", "workload.json", "survey.json"]
    ):
        raise ValueError("Final evidence changed")
    frozen = _read(check / "freeze.json")
    if (
        frozen["study_sha256"] != digest((root / "study.json").read_bytes())
        or frozen["artifacts"] != _hashes(directory, OUTPUTS)
        or frozen["plan"] != winner["plan"]
        or frozen["method_sha256"] != state["method_sha256"]
    ):
        raise ValueError("Run differs from the frozen candidate")
    if "recheck.py" in files or any(
        n.startswith("mp_release/") or n == "mp_release.py" for n in files
    ):
        raise ValueError("The package export reserves recheck.py and mp_release")
    dest.mkdir(parents=True, exist_ok=False)
    bundle = dest / "mp_release"
    bundle.mkdir()
    for name, data in files.items():
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    shutil.copyfile(root / "application.json", dest / "application.json")
    for name in OUTPUTS:
        shutil.copyfile(directory / name, bundle / name)
    if _hashes(bundle, OUTPUTS) != frozen["artifacts"]:
        raise ValueError("Candidate changed while packaging")
    shutil.copyfile(check / "workload.json", bundle / "workload.json")
    (bundle / "__init__.py").write_text(BOOTSTRAP, encoding="utf-8")
    (dest / "recheck.py").write_text(REPLAY, encoding="utf-8")
    # The isolated reference worker and its codecs are vendored so replay needs
    # no installed project, network connection, model or agent.
    runtime = bundle / "runtime" / "morphproof"
    (runtime / "app").mkdir(parents=True)
    (runtime / "__init__.py").write_text("")
    (runtime / "app" / "__init__.py").write_text("")
    engine = Path(__file__).parent.parent
    for name in [
        "contracts.py",
        "worker.py",
        "app/spec.py",
        "app/profile.py",
        "app/survey.py",
        "app/routing.py",
        "app/worker.py",
    ]:
        shutil.copyfile(engine / name, runtime / name)
    (dest / "MORPHPROOF-LICENSE").write_text(LICENSE, encoding="utf-8")
    release = dict(
        schema="morphproof/release@1",
        plan=winner["plan"],
        application_sha256=state["application_sha256"],
        observations_sha256=digest(
            canonical(_read(check / "survey.json")["observations"])
        ),
        abi=report["executions"][0]["abi"],
        retained_requests=report.get("retained_requests", []),
        system=state["system"],
        arch=state["arch"],
        python=state["python"],
        files=_hashes(
            dest,
            sorted(
                p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()
            ),
        ),
    )
    save(bundle / "release.json", release)
    (dest / "RUN.md").write_text(
        "# Tested application overlay\n\nRun \x60python -I recheck.py\x60 before use. "
        "Keep the application's Python dependencies installed. The bundled library targets "
        + state["system"]
        + " "
        + state["arch"]
        + ". Rebuild and reverify on other hosts.\n\n"
        "Import your modules from this directory as usual. The original implementation is initially active. "
        "Switch only between calls. Keep the returned router to roll back.\n\n"
        "\x60\x60\x60python\nimport mp_release\nrouter = mp_release.enable()\n"
        "# Call your original public API.\nrouter.rollback()\n\x60\x60\x60\n\n"
        "The input workload and original source are included. Check privacy and source licenses before sharing.\n",
        encoding="utf-8",
    )
    return release


LICENSE = 'MIT License\n\nCopyright (c) 2026 Nazeeh\n\nPermission is hereby granted, free of charge, to any person obtaining a copy\nof this software and associated documentation files (the "Software"), to deal\nin the Software without restriction, including without limitation the rights\nto use, copy, modify, merge, publish, distribute, sublicense, and/or sell\ncopies of the Software, and to permit persons to whom the Software is\nfurnished to do so, subject to the following conditions:\n\nThe above copyright notice and this permission notice shall be included in all\ncopies or substantial portions of the Software.\n\nTHE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR\nIMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,\nFITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE\nAUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER\nLIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,\nOUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE\nSOFTWARE.\n'
