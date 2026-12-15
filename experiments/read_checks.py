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

                def rank(row):
                    if not isinstance(row, dict):
                        raise ValueError("Incomplete numeric record")
                    if "development" in row:
                        return 0
                    if "plan" in row:
                        return 1
                    if "alternative" in row:
                        return 2
                    if "joint" in row:
                        return 4 if isinstance(row["joint"], dict) else 3
                    if "plans" in row:
                        return 5
                    raise ValueError("Unknown check record")

                rows.sort(key=rank)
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
