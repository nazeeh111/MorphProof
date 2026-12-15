"""Prospective, pinned external PNG inputs. See image-protocol.md before use."""

from __future__ import annotations

import argparse
import base64
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from time import perf_counter_ns

from morphproof.app import accept, migrate, package
from morphproof.app.spec import application, canonical, digest, loads, save
from morphproof.app.study import method
from morphproof.app.survey import collect
from ci_summary import compact, measurements, paths
from panel import alternative, environment

ENGINE = "5689e8258b7c73edcdf0660d1883ca661496d7d7"
METHOD = "98da85ef1d24e7e96d45acae50c4e048a545e08aa93dad24dc726423373a38c9"
REPO = "hfg-gmuend/openmoji"
REV = "122132b88b586f31f75e50794908a81c9718314e"
SETS = {72: 6, 618: 4}
PNG = Path(__file__).resolve().parents[1] / "examples" / "png"


def read(path):
    return loads(path.read_bytes())


def api(path):
    args = ["gh", "api", f"repos/{REPO}/git/{path}"]
    for retry in range(3):
        try:
            return json.loads(subprocess.check_output(args, timeout=75))
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
            # Repeat only the same read of an immutable object, never a trial.
            if retry == 2:
                raise


def tree(oid):
    result = api("trees/" + oid)
    if result["truncated"]:
        raise ValueError("Incomplete directory listing")
    return result["tree"]


def child(items, name):
    hits = [
        row["sha"] for row in items if row["path"] == name and row["type"] == "tree"
    ]
    if len(hits) != 1:
        raise ValueError("Missing directory " + name)
    return hits[0]


def choose(items, size):
    directory = f"color/{size}x{size}/"
    paths = {
        directory + row["path"]: row["sha"]
        for row in items
        if row["type"] == "blob"
        and row["mode"] in ("100644", "100755")
        and row["path"].endswith(".png")
    }
    selected = sorted(paths, key=lambda p: (digest(p.encode()), p))[: SETS[size]]
    if len(selected) != SETS[size]:
        raise ValueError("Insufficient PNG files")
    return [dict(path=p, blob=paths[p]) for p in selected]


def material(row, size):
    blob = api("blobs/" + row["blob"])
    if blob.get("encoding") != "base64":
        raise ValueError("Expected a base64 Git blob")
    data = base64.b64decode("".join(blob["content"].split()), validate=True)
    oid = sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if oid != row["blob"] or not data.startswith(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    ):
        raise ValueError("Git object identity or PNG header mismatch")
    width, height, depth, color = struct.unpack(">IIBB", data[16:26])
    if width != size or height != size:
        raise ValueError("Unexpected image dimensions")
    row.update(
        sha256=sha256(data).hexdigest(),
        bytes=len(data),
        bit_depth=depth,
        color_type=color,
    )
    return dict(
        id=Path(row["path"]).stem, args=[{"$bytes": base64.b64encode(data).decode()}]
    )


def notice(tag, record):
    line = compact(record).replace("%", "%25").replace("\n", "%0A").replace("\r", "%0D")
    print(f"::notice title=external-{tag}::{line}", flush=True)


def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    if method() != METHOD:
        raise ValueError("Use the pinned engine checkout in image-protocol.md")
    if (
        application(PNG / "application.json")[2]
        != "ce6bef978c2ebb3a748589b4e91e8c69c8df7d792b2f83b09b7830f49b8dec5e"
        or digest((PNG / "probe.json").read_bytes())
        != "9a08631444e2410ee1fcd9e3a985ac0beeb7b7c1d5b5b1202f20dc3a903934ef"
    ):
        raise ValueError("The application or probes differ from the frozen selection")
    study = migrate(
        PNG / "application.json", PNG / "probe.json", root / "study", budget=2
    )
    freeze = dict(
        method=method(),
        source_revision=ENGINE,
        corpus=REPO,
        corpus_revision=REV,
        harness_revision=os.environ.get("GITHUB_SHA"),
        application=study["application_sha256"],
        environment=environment(),
        study_sha256=digest((root / "study/study.json").read_bytes()),
        decision=study["decision"],
        selected=study["selected"],
        preparation_ns=study["prepare_ns"],
        attempts=[
            dict(
                id=a["id"],
                plan=a["plan"],
                status=a["status"],
                summary=a.get("summary"),
                wall_ns=a["wall_ns"],
                pairs=a.get("pairs", []),
            )
            for g in study["generations"]
            for a in g["attempts"]
        ],
        builds=[
            dict(build_ns=g.get("build_ns"), artifacts=g.get("artifacts"))
            for g in study["generations"]
        ],
    )
    save(root / "selection.json", freeze)
    notice("freeze", freeze)


def test_set(root, freeze, size):
    started = perf_counter_ns()
    report = dict(
        size=size,
        decision="original",
        status="incomplete",
        selection_sha256=digest(canonical(freeze)),
    )
    folder = root / str(size)
    folder.mkdir(exist_ok=False)
    record = folder / "result.json"
    save(record, report)
    try:
        color = child(tree(REV), "color")
        entries = tree(child(tree(color), f"{size}x{size}"))
        report["sources"] = choose(entries, size)
        save(record, report)
        rows = [material(r, size) for r in report["sources"]]
        report["acquisition_ns"] = perf_counter_ns() - started
        if len({r["sha256"] for r in report["sources"]}) != len(rows):
            raise ValueError("Duplicate images")
        save(folder / "workload.json", rows)
        report["workload_sha256"] = digest(canonical(rows))
        save(record, report)
        m, files, _ = application(PNG / "application.json")
        challenge = folder / "accept"
        if freeze["selected"]:
            outcome = accept(root / "study", folder / "workload.json", challenge)
            truth = read(challenge / "survey.json")
            plan = outcome["plan"]
            targets = read(root / "study/edit/regions.json")["targets"]
            report.update(
                status=outcome["status"],
                plan=plan,
                purpose=outcome["purpose"],
                fresh=measurements(outcome),
                route=paths(outcome, plan, targets),
            )
            if "error" in outcome:
                report["error"] = outcome["error"].splitlines()[0][:160]
            if outcome["decision"] == "candidate":
                package(root / "study", challenge, folder / "delivery")
                replay = subprocess.check_output(
                    [sys.executable, "-I", str(folder / "delivery/recheck.py")],
                    text=True,
                    timeout=500,
                )
                report["offline"] = json.loads(replay)
                report["decision"] = "candidate"
        else:
            truth = collect(m, files, rows)
            report["status"] = "not-selected"
        report["reference"] = digest(canonical(truth["observations"]))
        report["reference_filters"] = {
            k: v["calls"]
            for k, v in truth["graph"]["nodes"].items()
            if k.startswith("png:undo_filter_")
        }
        save(record, report)
        other = alternative("png", m, files, rows, truth)
        save(folder / "pillow.json", other)
        report["pillow"] = dict(status=other["status"], fresh=measurements(other))
    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        KeyError,
    ) as exc:
        report["status"] = "incomplete"
        report["error"] = (
            type(exc).__name__
            + ": "
            + str(exc).splitlines()[0][:180].replace(str(Path.cwd()), "<checkout>")
        )
    finally:
        report["total_ns"] = perf_counter_ns() - started
        save(record, report)
        notice(str(size), report)


def evaluate(root):
    freeze = read(root / "selection.json")
    if (
        method() != METHOD
        or freeze["method"] != METHOD
        or digest((root / "study/study.json").read_bytes()) != freeze["study_sha256"]
    ):
        raise ValueError("Choice changed before evaluation")
    for size in SETS:
        test_set(root, freeze, size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["prepare", "evaluate"])
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    (prepare if a.phase == "prepare" else evaluate)(a.output)
