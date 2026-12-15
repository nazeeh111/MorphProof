"""Save public benchmark annotations from one MorphProof workflow run.

This reads normal CI notices, not the full downloadable artifact. Requires
a configured GitHub CLI. It neither executes subject code nor triggers CI.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import json
import subprocess


REPO = "nazeeh111/MorphProof"


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/{path}"]))


def panel_records(rows):
    """Reassemble the named tables. Fail on a partial or malformed notice."""
    if not all(isinstance(r, dict) for r in rows):
        raise ValueError("Incomplete panel check. Read the raw artifact for this run.")
    (header,) = [r for r in rows if "panel" in r]
    columns = header["columns"]
    if columns != [
        "original_ns",
        "candidate_ns",
        "original_cpu_ns",
        "candidate_cpu_ns",
    ]:
        raise ValueError("Unknown timing columns")
    dev = {**header["panel"], "development": {}}
    tables = sorted((r for r in rows if "attempts" in r), key=lambda r: r["first"])
    for i, t in enumerate(tables):
        if i != t["first"] or dev["development"].keys() & t["attempts"].keys():
            raise ValueError("Missing or duplicate development trial")
        dev["development"].update(t["attempts"])
    routes = {r["route_for"]: r["trace"] for r in rows if "route_for" in r}
    trials = []
    for row in sorted((r for r in rows if "plan" in r), key=lambda r: r["plan"]):
        trial = row["fresh"]
        trial["pairs"] = [dict(zip(columns, p, strict=True)) for p in trial["pairs"]]
        if "trace" not in trial:
            trial["trace"] = routes.pop(row["plan"])
        trace = trial["trace"]
        if trace:
            for side in ["original_receivers", "tested_receivers"]:
                for batch in trace[side]:
                    for event in batch:
                        event[0] = trace["receiver_classes"][event[0]]
        trials.append(row)
    (alt,) = [r for r in rows if "alternative" in r]
    used = {k for data in header["costs"].values() for k in data["ids"]}
    if (
        routes
        or used != dev["development"].keys()
        or {r["plan"] for r in trials} != header["setup"]["plans"].keys()
    ):
        raise ValueError("Incomplete panel evidence")
    return [dev, *trials, alt, header["selections"], header["costs"], header["setup"]]


def collect(run_id):
    info = api(f"actions/runs/{run_id}")
    if info["status"] != "completed":
        raise ValueError("The workflow has not finished")
    checks = {}
    for job in api(f"actions/runs/{run_id}/jobs?per_page=100")["jobs"]:
        rows = []
        for item in api(f"check-runs/{job['id']}/annotations?per_page=100"):
            tag = item.get("title") or ""
            if not (
                tag.startswith(("panel-", "external-"))
                or tag in ("agents", "comparisons", "portable", "py2many")
            ):
                continue
            if item["annotation_level"] != "notice":
                continue
            try:
                data = json.loads(item["message"])
            except json.JSONDecodeError:
                data = item["message"]
            rows.append(data)
        if rows:
            # Check annotation order may vary. Normalize by data type.
            if job["name"].startswith("regions ("):
                rows = panel_records(rows)
            checks[job["name"]] = dict(
                url=job["html_url"], conclusion=job["conclusion"], notices=rows
            )
    if not checks:
        raise ValueError("No benchmark annotations")
    return dict(commit=info["head_sha"], workflow_run=info["html_url"], checks=checks)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("run_id", type=int)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    data = collect(args.run_id)
    with args.destination.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")
    print(data["commit"], list(data["checks"]))
