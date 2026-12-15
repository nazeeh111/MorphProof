"""Pair a study's development choice directly with a supplied entry module."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter_ns

from .challenge import Challenge, difference, metrics, route_check
from .decision import summary, violations
from .spec import DEPENDENCIES, cases, digest, module_path, save
from .study import _open, _read, lock, selected_build


def dependencies(names):
    if isinstance(names, (str, bytes)) or any(n not in DEPENDENCIES for n in names):
        raise ValueError("Supply only supported dependency preloads")
    packages = {}
    for name in names:
        pkg = {"PIL": "Pillow"}.get(name.split(".")[0], name.split(".")[0])
        try:
            packages[pkg] = version(pkg)
        except PackageNotFoundError:
            packages[pkg] = None
    return packages


def compare_workload(tester, plan, source, preload=()):
    """The incumbent can be pure Python or the tested native plan.

    Both sides must match the independent observations of the untouched
    application. No substitution, rollback grant or activation occurs here.
    """
    start = perf_counter_ns()
    m = tester.manifest
    imports = list(dict.fromkeys([*m.get("dependencies", []), *preload]))
    versions = dependencies(imports)
    alternate = dict(m, dependencies=imports)
    files = dict(tester.files)
    module = module_path(m["entry"], files)
    files[module] = source
    other = Challenge(
        alternate,
        files,
        tester.rows,
        dict(observations=tester.reference, graph=tester.graph),
        None,
        {},
    )
    ledger, pairs = [], []
    result = dict(
        status="incomplete",
        advice="no-comparison",
        roles=dict(
            original="selected plan" if plan else "original application",
            candidate="alternative module",
        ),
        module=module,
        alternative_sha256=digest(source),
        dependencies=versions,
        plan=plan,
        pairs=pairs,
        executions=ledger,
    )
    try:
        for i, mode in enumerate(("profile", "memory", *["time"] * 5)):
            pair = {}
            for side in (
                ("original", "candidate") if i % 2 == 0 else ("candidate", "original")
            ):
                current = side == "original"
                runner = tester if current else other
                try:
                    output = runner.call(plan if current else None, mode, ledger)
                finally:
                    ledger[-1]["side"] = side
                mismatch = difference(tester.reference, output["observations"])
                if mismatch:
                    result.update(
                        status="incompatible", mismatch=mismatch, failed_side=side
                    )
                    return result
                if current and plan:
                    route_check(tester.targets, tester.graph, plan, output)
                if mode == "time":
                    pair[side + "_ns"] = sum(output["elapsed_ns"])
                    pair[side + "_cpu_ns"] = sum(output["cpu_ns"])
            if mode == "time":
                pairs.append(pair)
        score = summary(pairs)
        performance = metrics(ledger, tester.rows)
        limits = violations(m.get("performance", {}), score, performance)
        result.update(
            status="compatible",
            summary=score,
            metrics=performance,
            violations=limits,
            advice="review-alternative"
            if score["useful"] and not limits
            else "keep-selection",
        )
    except (ValueError, OSError, RuntimeError) as exc:
        result.update(status="error", error=str(exc))
    finally:
        result["wall_ns"] = perf_counter_ns() - start
    return result


def compare(study, alternative, output, *, preload=()):
    """Benchmark one reviewed Python replacement on the development workload.

    The replacement occupies the entry module's existing path. All other
    files, calls, state observers and effect rules remain unchanged.
    """
    root, dest = Path(study).resolve(), Path(output).resolve()
    path = Path(alternative)
    if (
        path.is_symlink()
        or not path.is_file()
        or path.suffix != ".py"
        or path.stat().st_size > 2**22
    ):
        raise ValueError("Use a regular Python entry module up to four MiB")
    if not isinstance(preload, (list, tuple)):
        raise ValueError("Supply preload as a list of module names")
    dependencies(preload)
    source = path.read_bytes()
    with lock(root):
        state, m, files = _open(root)
        if state.get("decision") not in ("original", "candidate"):
            raise ValueError("Finish development before comparing an alternative")
        plan = directory = None
        targets = {}
        if state.get("decision") == "candidate":
            _, _, _, directory, selected = selected_build(root)
            plan = selected["plan"]
            targets = _read(directory / "regions.json")["targets"]
        if source == files[module_path(m["entry"], files)]:
            raise ValueError("The alternative is identical to the entry source")
        dest.mkdir(parents=True, exist_ok=False)
        (dest / "alternative.py").write_bytes(source)
        report = dict(
            schema="morphproof/comparison@1",
            purpose="development",
            study_sha256=digest((root / "study.json").read_bytes()),
            application_sha256=state["application_sha256"],
            method_sha256=state["method_sha256"],
            probe_sha256=state["probe_sha256"],
            alternative_sha256=digest(source),
            preload=list(preload),
            status="incomplete",
        )
        save(dest / "comparison.json", report)
        tester = Challenge(
            m,
            files,
            cases(root / "probe.json"),
            _read(root / "survey.json"),
            directory,
            targets,
        )
        trial = compare_workload(tester, plan, source, preload)
        _open(root)
        if plan:
            selected_build(root)
        if (
            path.read_bytes() != source
            or (dest / "alternative.py").read_bytes() != source
            or report["study_sha256"] != digest((root / "study.json").read_bytes())
        ):
            raise ValueError("The inputs changed during the comparison")
        report.update(trial)
        save(dest / "comparison.json", report)
        return report
