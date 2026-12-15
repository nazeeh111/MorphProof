"""Predeclared external inputs for the PyPNG application. See scientific-png.md."""

from __future__ import annotations

import argparse
import base64
from hashlib import sha1
import json
from pathlib import Path
import struct
import subprocess
import sys
from time import perf_counter_ns

from ci_summary import compact, measurements, paths
from image_holdout import PNG, notice, read
from inspect_images import histogram
from morphproof.app import accept, migrate, package
from morphproof.app.challenge import Challenge
from morphproof.app.comparison import compare_workload
from morphproof.app.spec import application, canonical, digest, save
from morphproof.app.study import method, selected_build
from morphproof.app.survey import collect
from panel import BASE, PRELOAD, environment

METHOD = "f7c0f1b04705c7c9db01be3e92e2f9a4df09d4090a2618b10758ad9752b07b68"
REV = "a160f384523ac70173d069954b7084bee79fb68e"
NAMES = ("astronaut", "camera", "coffee", "coins")
APP = "ce6bef978c2ebb3a748589b4e91e8c69c8df7d792b2f83b09b7830f49b8dec5e"
PROBES = "9a08631444e2410ee1fcd9e3a985ac0beeb7b7c1d5b5b1202f20dc3a903934ef"
FILTERS = ("none", "sub", "up", "average", "paeth")


def publish(root, name, data):
    """Each public record fits a single GitHub check annotation."""
    record = {name: data}
    save(root / (name + ".json"), record)
    if len(compact(record).encode()) > 3990:
        raise ValueError("Public check table is too long: " + name)
    notice("scientific-" + name, record)


def prepare(root):
    start = perf_counter_ns()
    root.mkdir(parents=True, exist_ok=False)
    if (
        method() != METHOD
        or application(PNG / "application.json")[2] != APP
        or digest((PNG / "probe.json").read_bytes()) != PROBES
    ):
        raise ValueError("Changed application, method or development calls")
    study = migrate(
        PNG / "application.json", PNG / "probe.json", root / "study", budget=2
    )
    (generation,) = study["generations"] or [dict(attempts=[])]
    publish(
        root,
        "selection",
        dict(
            method=method(),
            environment=environment(),
            source_revision=REV,
            files=NAMES,
            application=APP,
            probes=PROBES,
            study_sha256=digest((root / "study/study.json").read_bytes()),
            selected=study["selected"],
            decision=study["decision"],
            prepare_ns=study["prepare_ns"],
            build_ns=generation.get("build_ns"),
            build=generation.get("artifacts"),
            attempts=[
                {
                    k: row.get(k)
                    for k in (
                        "id",
                        "plan",
                        "status",
                        "wall_ns",
                        "pairs",
                        "summary",
                        "violations",
                    )
                }
                for row in generation["attempts"]
            ],
            elapsed_ns=perf_counter_ns() - start,
        ),
    )


def material(name, data, oid):
    if sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() != oid:
        raise ValueError("Git blob identity mismatch")
    counts = histogram(data, photographic=True)
    width, height, bits, color = struct.unpack(">IIBB", data[16:26])
    meta = dict(
        name=name,
        blob=oid,
        sha256=digest(data),
        size_bytes=len(data),
        width=width,
        height=height,
        bits=bits,
        color=color,
        filters={FILTERS[k]: v for k, v in sorted(counts.items())},
    )
    return meta, dict(id=name, args=[{"$bytes": base64.b64encode(data).decode()}])


def inputs(repository):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repository), *args])

    if git("rev-parse", "HEAD").decode().strip() != REV:
        raise ValueError("Wrong data revision")
    sources, rows = [], []
    for name in NAMES:
        path = f"skimage/data/{name}.png"
        entry = git("ls-tree", REV, "--", path).decode().strip().split()
        if len(entry) != 4 or entry[:2] != ["100644", "blob"] or entry[3] != path:
            raise ValueError("Missing regular Git blob: " + path)
        meta, call = material(name, git("cat-file", "blob", entry[2]), entry[2])
        sources.append(meta)
        rows.append(call)
    if len(set(s["sha256"] for s in sources)) != len(rows):
        raise ValueError("Repeated input")
    return sources, rows


def compare(root, tester, plan, name):
    result = compare_workload(
        tester,
        plan,
        (BASE / "experiments/alternatives/png.py").read_bytes(),
        PRELOAD["png"],
    )
    save(root / (name + "-workers.json"), result)
    data = measurements(result)
    data.update(
        {k: result[k] for k in ("status", "roles", "advice", "alternative_sha256")}
    )
    publish(root, name, data)


def check_filters(sources, plan, trace, abi):
    """Check the profiled and native path against the file format, per image."""
    keys = plan["members"]
    rows = [
        [s["filters"].get(k.removeprefix("png:undo_filter_"), 0) for k in keys]
        for s in sources
    ]
    if not trace or trace["logical"] != 3 * rows:
        raise ValueError("Per-file scanline census disagrees with the source")
    expected = [0] * len(keys)
    for row, seen in zip(rows, trace["native"][: len(rows)], strict=True):
        expected = [a + b for a, b in zip(expected, row, strict=True)]
        if expected != seen:
            raise ValueError("Per-file filter crossings disagree")
    if abi != dict(zip(keys, expected, strict=True)):
        raise ValueError("Unexpected filter crossings")


def evaluate(root, repository):
    start = perf_counter_ns()
    study = root / "study"
    selection = read(root / "selection.json")["selection"]
    if (
        method() != METHOD
        or selection["method"] != METHOD
        or digest((study / "study.json").read_bytes()) != selection["study_sha256"]
    ):
        raise ValueError("Selection changed")
    sources, rows = inputs(repository)
    save(root / "workload.json", rows)
    publish(
        root,
        "sources",
        dict(
            files=sources,
            workload_sha256=digest(canonical(rows)),
            local_read_ns=perf_counter_ns() - start,
        ),
    )
    manifest, files, key = application(PNG / "application.json")
    if key != APP:
        raise ValueError("Application differs")
    plan = directory = None
    targets = {}
    outcome = None
    if selection["selected"]:
        _, _, _, directory, winner = selected_build(study)
        if winner["id"] != selection["selected"]:
            raise ValueError("Unexpected plan")
        targets = read(directory / "regions.json")["targets"]
        outcome = accept(study, root / "workload.json", root / "accept")
        truth = read(root / "accept/survey.json")
    else:
        truth = collect(manifest, files, rows)
        save(root / "original.json", truth)

    expected = {
        "png:undo_filter_" + f: sum(s["filters"].get(f, 0) for s in sources)
        for f in FILTERS[1:]
    }
    observed = {k: truth["graph"]["nodes"].get(k, {}).get("calls", 0) for k in expected}
    publish(
        root,
        "reference",
        dict(
            result_sha256=digest(canonical(truth["observations"])),
            observations=truth["observations"],
            calls=observed,
            dispatches=truth["graph"]["nodes"]["png:Reader.undo_filter"]["calls"],
        ),
    )
    if observed != expected:
        raise ValueError("The scanline census disagrees with the source profile")
    if outcome:
        data = measurements(outcome)
        remaining = data.pop("remaining")
        data.update(
            {
                k: outcome.get(k)
                for k in ("decision", "purpose", "status", "coverage_gaps")
            }
        )
        publish(root, "entry", data)
        trace = paths(outcome, winner["plan"], targets)
        publish(root, "routing", dict(trace=trace, still_python=remaining))
        if outcome["status"] == "compatible" and outcome["rollback"] == "compatible":
            plan = winner["plan"]
            check_filters(sources, plan, trace, data["abi"])

    tester = Challenge(manifest, files, rows, truth, directory, targets)
    compare(root, tester, None, "pillow")
    if plan:
        compare(root, tester, plan, "direct")
    delivered = {}
    if outcome and outcome["decision"] == "candidate":
        release = root / "delivery"
        package(study, root / "accept", release)
        for name, cmd in [
            ("offline", [release / "recheck.py"]),
            ("live", [BASE / "experiments/check_install.py", release]),
        ]:
            delivered[name] = json.loads(
                subprocess.check_output([sys.executable, "-I", *cmd], timeout=500)
            )
    publish(
        root,
        "finish",
        dict(delivery=delivered, evaluation_ns=perf_counter_ns() - start),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--evaluate", type=Path, metavar="PINNED_CHECKOUT")
    args = parser.parse_args()
    if args.evaluate:
        evaluate(args.output.resolve(), args.evaluate.resolve())
    else:
        prepare(args.output.resolve())
