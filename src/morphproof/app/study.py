"""Content-bound, resumable development attempts and separate acceptance runs."""

from __future__ import annotations

import platform
from pathlib import Path
import shutil
from time import perf_counter_ns
from contextlib import contextmanager

from .build import compile_source, library_name
from .challenge import Challenge, difference
from .decision import alternatives, choose, order, restrict
from .lower import emit
from .spec import application, canonical, cases, digest, loads, save
from .survey import collect, validate_reference


def _read(path):
    return loads(path.read_bytes())


def _hashes(directory, names):
    result = {}
    for name in names:
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or linked input: {name}")
        result[name] = digest(path.read_bytes())
    return result


EDIT = ["port.rs", "bindings.py"]
INPUTS = [*EDIT, "regions.json"]
OUTPUTS = [*INPUTS, "build.json", library_name()]


def method():
    src = Path(__file__).parent
    return digest(
        canonical(
            [
                _hashes(src, sorted(p.name for p in src.glob("*.py"))),
                _hashes(
                    src.parent,
                    ["transform.py", "oracle.py", "worker.py", "contracts.py"],
                ),
            ]
        )
    )


@contextmanager
def lock(path):
    """Concurrent writers must not mix attempt directories."""
    marker = path / "running.lock"
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        raise ValueError(
            "Run busy. After a crash check for a live writer before removing running.lock."
        ) from None
    try:
        yield
    finally:
        marker.unlink()


def _init(root, manifest, files, key, rows, strategy, budget):
    start = perf_counter_ns()
    save(root / "application.json", manifest)
    save(root / "probe.json", rows)
    for name, data in files.items():
        dst = root / name
        dst.parent.mkdir(exist_ok=True, parents=True)
        dst.write_bytes(data)
    survey = collect(manifest, files, rows)
    save(root / "survey.json", survey)
    targets, declined = emit(root / "edit", manifest, files)
    graph = survey["graph"]
    plans = restrict(alternatives(targets, graph), strategy, targets, graph)
    save(root / "plans.json", plans)
    frozen = [
        "application.json",
        "probe.json",
        "plans.json",
        "survey.json",
        "edit/regions.json",
        *files,
    ]
    state = dict(
        schema="morphproof/study@1",
        strategy=strategy,
        budget=budget,
        python=platform.python_version(),
        system=platform.system(),
        arch=platform.machine(),
        method_sha256=method(),
        application_sha256=key,
        probe_sha256=digest(canonical(rows)),
        frozen=_hashes(root, frozen),
        declined=declined,
        generations=[],
        prepare_ns=perf_counter_ns() - start,
    )
    save(root / "study.json", state)
    return state


def _open(root):
    state = _read(root / "study.json")
    if state["method_sha256"] != method():
        raise ValueError("Migration engine changed. Use a fresh output directory.")
    if state["frozen"] != _hashes(root, state["frozen"]):
        raise ValueError("Frozen application, workload or plan changed")
    manifest, files, key = application(root / "application.json")
    if key != state["application_sha256"]:
        raise ValueError("Reference snapshot changed")
    return state, manifest, files


def _run(root, state, manifest, files, rows):
    survey = _read(root / "survey.json")
    plans = _read(root / "plans.json")
    targets = _read(root / "edit/regions.json")["targets"]
    generations = state["generations"]
    changes = _hashes(root / "edit", INPUTS)
    if not plans:
        state.update(
            decision="original",
            reason="No observed, supported region in the selected search",
            selected=None,
        )
        save(root / "study.json", state)
        return state
    if not generations or generations[-1]["inputs"] != changes:
        gen = dict(
            index=len(generations) + 1, inputs=changes, attempts=[], status="prepared"
        )
        generations.append(gen)
        save(root / "study.json", state)
    gen = generations[-1]
    directory = root / f"attempt-{gen['index']:03}"
    if gen["status"] in ("prepared", "build_failed", "building"):
        if directory.exists():
            if gen["status"] != "build_failed":
                gen["status"] = "interrupted"
            gen = dict(
                index=len(generations) + 1,
                inputs=changes,
                attempts=[],
                status="prepared",
            )
            generations.append(gen)
            directory = root / f"attempt-{gen['index']:03}"
        directory.mkdir()
        for name in INPUTS:
            shutil.copyfile(root / "edit" / name, directory / name)
        if changes != _hashes(directory, INPUTS):
            raise ValueError("Edits changed during snapshot")
        gen.update(status="building")
        state.update(selected=None, decision="pending")
        save(root / "study.json", state)
        started = perf_counter_ns()
        try:
            receipt = compile_source(directory)
        except Exception as exc:
            gen.update(
                status="build_failed",
                error=str(exc),
                build_ns=perf_counter_ns() - started,
            )
            save(root / "study.json", state)
            raise
        gen.update(
            artifacts=_hashes(directory, OUTPUTS),
            build_ns=perf_counter_ns() - started,
            diagnostics=receipt["diagnostics"],
            status="testing",
        )
        save(root / "study.json", state)
    if gen["artifacts"] != _hashes(directory, OUTPUTS):
        raise ValueError("Attempt changed. Edit only edit/port.rs or edit/bindings.py")
    tester = Challenge(manifest, files, rows, survey, directory, targets)
    attempts = gen["attempts"]
    for a in attempts:
        if a.get("status") == "started":
            a.update(
                status="interrupted", error="Execution cost unknown after interruption"
            )
    while True:
        finished = [a for a in attempts if a["status"] != "interrupted"]
        pending = [p for p in plans if not any(p == a["plan"] for a in finished)]
        if not pending or len(finished) >= state["budget"]:
            break
        trial = order(pending, targets, survey["graph"], finished, state["strategy"])[0]
        trial.update(status="started")
        attempts.append(trial)
        save(root / "study.json", state)
        trial.update(tester.test(trial["plan"]))
        if state["method_sha256"] != method():
            raise ValueError("Migration engine changed during testing")
        if gen["artifacts"] != _hashes(directory, OUTPUTS) or state[
            "frozen"
        ] != _hashes(root, state["frozen"]):
            raise ValueError("Attempt or reference changed during testing")
        save(root / "study.json", state)
    selected = choose(attempts)
    gen.update(status="complete")
    if selected:
        state.update(
            selected=selected["id"],
            decision="candidate",
            reason="Paired application latency improved on the development workload",
        )
    else:
        state.update(
            selected=None,
            decision="original",
            reason="No eligible improvement on the development workload",
        )
    save(root / "study.json", state)
    return state


def migrate(
    application_path,
    workload,
    output,
    *,
    strategy="joint",
    budget=6,
    resume=False,
    prepare_only=False,
):
    """Resume with the same inputs. An edit starts a fresh attempt and retains all failures."""
    if prepare_only and resume:
        raise ValueError("Use --prepare-only for the initial generation")
    if type(budget) is not int or not 1 <= budget <= 64:
        raise ValueError("Plan budget must be between 1 and 64")
    root = Path(output).resolve()
    root.mkdir(parents=True, exist_ok=True)
    manifest, files, key = application(application_path)
    rows = cases(workload)
    if not resume and any(root.iterdir()):
        raise ValueError("Use --resume or choose an empty output directory")
    with lock(root):
        if resume:
            state, _, _ = _open(root)
            if (
                key != state["application_sha256"]
                or digest(canonical(rows)) != state["probe_sha256"]
            ):
                raise ValueError("Source or workload changed. Begin a fresh study.")
        else:
            state = _init(root, manifest, files, key, rows, strategy, budget)
        if prepare_only:
            state.update(
                selected=None,
                decision="pending",
                reason="Sources generated. Resume to build and check.",
            )
            save(root / "study.json", state)
            return state
        result = _run(root, state, manifest, files, rows)
        if application(application_path)[2] != key or canonical(rows) != canonical(
            cases(workload)
        ):
            raise ValueError("Source or workload changed during migration")
        return result


def selected_build(root):
    state, manifest, files = _open(root)
    if not state.get("selected"):
        raise ValueError(
            "The development decision retained the original. No candidate is approved."
        )
    gen = state["generations"][-1]
    directory = root / f"attempt-{gen['index']:03}"
    if (
        gen["status"] != "complete"
        or gen["artifacts"] != _hashes(directory, OUTPUTS)
        or gen["inputs"] != _hashes(root / "edit", INPUTS)
    ):
        raise ValueError("Candidate changed or incomplete. Resume the study first.")
    winner = choose(gen["attempts"])
    if not winner or winner["id"] != state["selected"]:
        raise ValueError("Inconsistent selection")
    return state, manifest, files, directory, winner


def accept(output, workload, evaluation):
    """Freeze the choice before any independent observations. No retuning on failure."""
    root = Path(output).resolve()
    dest = Path(evaluation).resolve()
    with lock(root):
        state, manifest, files, directory, winner = selected_build(root)
        dest.mkdir(parents=True, exist_ok=False)
        freeze = dict(
            study_sha256=digest((root / "study.json").read_bytes()),
            method_sha256=state["method_sha256"],
            plan=winner["plan"],
            artifacts=state["generations"][-1]["artifacts"],
        )
        rows = cases(workload)
        # Mark exposure before a worker is allowed to see the inputs. A
        # crash or unsuccessful evaluation also consumes a challenge.
        log = root / "exposures.json"
        history = _read(log) if log.is_file() else []
        keys = [digest(canonical([row["args"], row.get("kwargs", {})])) for row in rows]
        entry = dict(
            workload_sha256=digest(canonical(rows)),
            study_sha256=freeze["study_sha256"],
            calls=keys,
            status="incomplete",
            index=len(history) + 1,
        )
        history.append(entry)
        save(log, history)
        freeze.update(exposure=entry["index"], workload_sha256=entry["workload_sha256"])
        save(dest / "freeze.json", freeze)
        survey = collect(manifest, files, rows)
        entry["observed"] = [o["input_sha256"] for o in survey["observations"]]
        repeated = any(
            set(keys).intersection(prev["calls"])
            or set(entry["observed"]).intersection(prev.get("observed", []))
            for prev in history[:-1]
        )
        entry["purpose"] = "replication" if repeated else "first-use"
        save(log, history)
        prior = {o["input_sha256"] for o in _read(root / "survey.json")["observations"]}
        if any(o["input_sha256"] in prior for o in survey["observations"]):
            raise ValueError("Final workload overlaps development inputs")
        save(dest / "workload.json", rows)
        save(dest / "survey.json", survey)
        targets = _read(directory / "regions.json")["targets"]
        tester = Challenge(manifest, files, rows, survey, directory, targets)
        outcome = tester.test(winner["plan"], shrink=False)
        outcome.update(
            decision="original",
            rollback="unverified",
            plan=winner["plan"],
            purpose=entry["purpose"],
            exposure=entry["index"],
        )
        if outcome["status"] == "compatible":
            # Three passes with the same objects stress N -> P -> N, including
            # calls immediately either side of each state transfer.
            sequence = rows * 3
            a = tester.call(None, "rollback", outcome["executions"], rows=sequence)
            validate_reference(sequence, a["observations"])
            b = tester.call(
                winner["plan"],
                "rollback",
                outcome["executions"],
                rows=sequence,
                rollback=[len(rows), 2 * len(rows)],
            )
            mismatch = difference(a["observations"], b["observations"])
            abi_trace = b["native_by_call"]
            first, off, end = (abi_trace[n * len(rows) - 1] for n in (1, 2, 3))
            if (
                set(first) != set(winner["plan"]["members"])
                or first != off
                or any(end.get(name, 0) <= count for name, count in first.items())
            ):
                outcome.update(
                    status="incompatible",
                    rollback="failed",
                    error="Native counters did not confirm native → original → native",
                )
            elif mismatch:
                outcome.update(
                    status="incompatible", rollback="failed", mismatch=mismatch
                )
            else:
                state_keys = [
                    k
                    for k in winner["plan"]["members"]
                    if targets[k]["kind"] == "state"
                ]
                if not live_transfer(b, state_keys, len(rows)):
                    outcome.update(
                        rollback="incomplete",
                        status="incomplete",
                        error="State transfer needs a live, changing instance across both switches",
                    )
                else:
                    outcome.update(rollback="compatible")
                    if outcome["summary"]["useful"] and not repeated:
                        outcome["decision"] = "candidate"
        if (
            freeze["study_sha256"] != digest((root / "study.json").read_bytes())
            or canonical(cases(workload)) != canonical(rows)
            or selected_build(root)[4] != winner
        ):
            raise ValueError("Changed inputs during independent verification")
        outcome["inputs"] = _hashes(
            dest, ["freeze.json", "workload.json", "survey.json"]
        )
        save(dest / "acceptance.json", outcome)
        entry.update(
            status=outcome["status"],
            decision=outcome["decision"],
            receipt=digest((dest / "acceptance.json").read_bytes()),
        )
        save(log, history)
        return outcome


def live_transfer(result, keys, n):
    """Require a surviving instance, and evidence it was exercised on both sides."""
    if [step["action"] for step in result.get("transitions", [])] != [
        "rollback",
        "enable",
        "rollback",
    ]:
        return False
    for key in keys:
        snapshots = [r["live"].get(key, {}) for r in result["transitions"]]
        shared = set.intersection(*(set(x) for x in snapshots))
        rows = [entry.get(key, {}) for entry in result["live_by_call"]]
        if not any(
            all(
                len({row[obj] for row in rows[i : i + n] if obj in row}) >= 2
                for i in (0, n, 2 * n)
            )
            for obj in shared
        ):
            return False
    return True
