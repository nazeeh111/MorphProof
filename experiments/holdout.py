"""Two predeclared, untouched source files. See protocol.md before running."""

from __future__ import annotations

import argparse
import ast
from pathlib import Path
import random
import subprocess
import sys
from time import perf_counter_ns
from tempfile import TemporaryDirectory
import os

from morphproof.app import migrate
from morphproof.app.challenge import Challenge, difference
from morphproof.app.spec import application, digest, canonical, save, loads
from morphproof.app.study import method
from morphproof.app.survey import collect, run, validate_reference

PIN = "680509fdac5756570812fac6f86f41438d710457"
TASKS = {
    "mean": (
        "TheAlgorithms/Python",
        "9059f70e80e3be3c987b9e7c20d63f5053b0d440",
        "maths/average_mean.py",
        "mean",
    ),
    "subarray": (
        "keon/algorithms",
        "bd1d152f9ec7331c69be662831610b003b10fc7a",
        "algorithms/arrays/max_subarray.py",
        "max_subarray",
    ),
}


def git(folder, *args):
    return subprocess.check_output(["git", "-C", str(folder), *args])


def material(folder, task):
    _, rev, name, function = TASKS[task]
    names = git(folder, "ls-tree", "--name-only", "-r", rev).decode().splitlines()
    if name not in names:
        choices = [path for path in names if path.endswith("/" + name.split("/")[-1])]
        if not choices:
            raise ValueError("No predeclared module")
        name = sorted(choices)[0]
    data = git(folder, "show", rev + ":" + name)
    tree = ast.parse(data)
    options = [
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef)
        and len(n.args.args) == 1
        and not n.name.startswith("_")
    ]
    if not options:
        raise ValueError("No public unary entry point")
    node = next((n for n in options if n.name == function), options[0])
    return data, name, node.name, node.args.args[0].arg


def inputs(task, param, trial):
    if not trial:
        samples = [
            [1.0, -2.0, 3.0],
            [-1.0, -3.0, -4.0],
            [0.0],
            [-0.0, 0.0, 1.0],
            [1e16, 1.0, -1e16],
        ]
        samples.append(
            [float(i % 17 - 8) for i in range(8192 if task == "mean" else 128)]
        )
    else:
        rng = random.Random(598251)
        samples = [
            [0.0, -0.0],
            [5.0],
            [-100.0, -0.25, -20.0],
            [3.0, -9.0, 5.0, 7.0, -2.0],
            [-1e17, 1.0, 1.0, 1e17],
            [5e-324, 5e-324, -5e-324],
        ]
        for n in (7, 31, 113, 16381 if task == "mean" else 191):
            samples.append([rng.uniform(-1024, 1024) for _ in range(n)])
    result = []
    for i, xs in enumerate(samples):
        row = dict(id=f"{task}-{int(trial)}-{i}", args=[xs])
        if i % 3 == 1:
            row = dict(id=row["id"], args=[], kwargs={param: xs})
        result.append(row)
    return result


def baseline(legacy, source, contract, workspace, rows, truth):
    start = perf_counter_ns()
    save(workspace / "schema1.json", contract)
    with TemporaryDirectory(prefix="v1-") as d:
        out = Path(d)
        env = dict(os.environ, PYTHONPATH=str(legacy.resolve() / "src"))
        cmd = [
            sys.executable,
            "-m",
            "morphproof",
            "transform",
            str(source.resolve()),
            "--contract",
            str((workspace / "schema1.json").resolve()),
            "--budget",
            "128",
            "-o",
            d,
        ]
        attempt = subprocess.run(
            cmd,
            env=env,
            cwd=d,
            text=True,
            capture_output=True,
            check=False,
            timeout=360,
        )
        info = dict(
            exit_code=attempt.returncode,
            wall_ns=perf_counter_ns() - start,
            error=attempt.stderr.replace(str(source.resolve()), "subject.py").replace(
                d, "[build]"
            )[-1000:],
        )
        if attempt.returncode == 0:
            libs = list(out.glob("_morphproof_native.*"))
            if len(libs) != 1:
                raise ValueError("Missing original artifact")
            files = {
                "subject.py": (out / "candidate.py").read_bytes(),
                libs[0].name: libs[0].read_bytes(),
            }
            m = dict(
                sources=["subject.py"],
                effects="pure",
                entry="subject:" + contract["functions"][0]["name"],
            )
            checks = []
            for _ in range(5):
                r = run(m, files, rows)
                problem = difference(truth, r.pop("observations"))
                checks.append(dict(mismatch=problem, **r))
            info["runs"] = checks
        return info


def prepare(repo, task, dest):
    data, relative, name, param = material(repo, task)
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "subject.py").write_bytes(data)
    save(
        dest / "application.json",
        dict(
            schema="morphproof/application@1",
            sources=["subject.py"],
            effects="pure",
            entry=f"subject:{name}",
            regions={f"subject:{name}": "auto"},
        ),
    )
    save(dest / "probe.json", inputs(task, param, False))
    save(
        dest / "provenance.json",
        dict(
            repo=TASKS[task][0],
            commit=TASKS[task][1],
            path=relative,
            function=name,
            param=param,
            sha256=digest(data),
        ),
    )
    return name, param


def evaluate(task, repo, dest, legacy):
    started = perf_counter_ns()
    info = dict(
        task=task,
        repo=TASKS[task][0],
        revision=TASKS[task][1],
        method=method(),
        status="incomplete",
        decision="original",
    )
    dest.mkdir(exist_ok=False, parents=True)
    try:
        if git(legacy, "rev-parse", "HEAD").decode().strip() != PIN:
            raise ValueError("Original checkout is not at the pinned revision")
        project = dest / "project"
        name, param = prepare(repo, task, project)
        info.update(loads((project / "provenance.json").read_bytes()))
        stage = dest / "study"
        state = migrate(
            project / "application.json", project / "probe.json", stage, budget=4
        )
        info.update(
            declined=state["declined"],
            prepare_ns=state["prepare_ns"],
            selection=state["selected"],
            attempts=state["generations"],
        )
        eligible = [
            a
            for g in state["generations"]
            for a in g["attempts"]
            if a.get("status") == "compatible"
        ]
        decision = next((a for a in eligible if a["id"] == state["selected"]), None)
        test = decision or (eligible[0] if eligible else None)
        save(
            dest / "selection.json",
            dict(
                plan=test["plan"] if test else None,
                selected=state["selected"],
                study_sha256=digest((stage / "study.json").read_bytes()),
            ),
        )
        m, files, _ = application(project / "application.json")
        rows = inputs(task, param, True)
        save(dest / "fresh.json", rows)
        truth = collect(m, files, rows)
        validate_reference(rows, truth["observations"])
        train = loads((stage / "survey.json").read_bytes())
        if {r["input_sha256"] for r in train["observations"]} & {
            r["input_sha256"] for r in truth["observations"]
        }:
            raise ValueError("Overlap")
        info.update(
            fresh_sha256=digest(canonical(rows)),
            reference=digest(canonical(truth["observations"])),
            original_ns=truth["application_ns"],
        )
        if test:
            folder = stage / "attempt-001"
            targets = loads((folder / "regions.json").read_bytes())["targets"]
            tester = Challenge(m, files, rows, truth, folder, targets)
            validation = tester.test(test["plan"], shrink=False)
            info.update(status=validation["status"], fresh=validation)
            if (
                decision
                and validation["status"] == "compatible"
                and validation["summary"]["useful"]
            ):
                from panel import rollback

                if rollback(tester, test["plan"], validation):
                    info["decision"] = "candidate"
        else:
            info["status"] = "unsupported" if not info["attempts"] else "failed"
        contract = {
            "schema": 1,
            "functions": [
                dict(
                    name=name,
                    parameter=param,
                    input="list[float]",
                    output="float",
                    max_length=256,
                    rtol=0.0,
                    atol=0.0,
                )
            ],
        }
        info["v1"] = baseline(
            legacy, project / "subject.py", contract, dest, rows, truth["observations"]
        )
    except (
        ValueError,
        RuntimeError,
        OSError,
        subprocess.SubprocessError,
        SyntaxError,
    ) as exc:
        info["error"] = str(exc)
    finally:
        info["elapsed_ns"] = perf_counter_ns() - started
        save(dest / "result.json", info)
    return info


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=TASKS)
    p.add_argument("repo", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--original", required=True, type=Path)
    a = p.parse_args()
    report = evaluate(a.task, a.repo, a.destination, a.original)
    print(
        report["task"],
        report["status"],
        report["decision"],
        str(report.get("error", ""))[:240],
    )
