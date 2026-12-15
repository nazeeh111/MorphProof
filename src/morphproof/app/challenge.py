"""An application-level oracle separate from candidate code and selection."""

from __future__ import annotations

from copy import deepcopy
from time import perf_counter_ns

from ..oracle import _shrink
from .decision import summary, violations
from .routing import check_requests, symbol
from .spec import canonical, digest
from .survey import run


def _where(left, right, path=()):
    """First unequal sub-observation, for shrinking the same defect."""
    if type(left) is type(right) is list:
        for i, (x, y) in enumerate(zip(left, right)):
            if canonical(x) != canonical(y):
                return _where(x, y, (*path, i))
    if type(left) is type(right) is dict:
        for k in left:
            if k in right and canonical(left[k]) != canonical(right[k]):
                return _where(left[k], right[k], (*path, k))
    return list(path)


def _route_at(result, case_id):
    hits = {}
    for row, counts in zip(result["observations"], result.get("native_by_call", [])):
        if row["id"] == case_id:
            return sorted(k for k, v in counts.items() if v > hits.get(k, 0))
        hits = counts
    return []


def difference(left, right):
    if len(left) != len(right):
        raise ValueError("Incomplete worker observation")
    for a, b in zip(left, right):
        for field in (
            "id",
            "input_sha256",
            "raises",
            "returns",
            "after",
            "effects",
            "state",
        ):
            if canonical(a.get(field)) != canonical(b.get(field)):
                return dict(
                    id=a["id"],
                    field=field,
                    path=_where(a.get(field), b.get(field)),
                    reference=a,
                    candidate=b,
                )
    return None


class CoverageError(ValueError):
    """The observations may match, but the input did not exercise a planned path."""

    def __init__(self, explanation, members):
        self.members = sorted(members)
        super().__init__(explanation + ": " + ", ".join(self.members))


def route_check(targets, original, plan, candidate):
    """Require per-symbol execution independent of matching return values."""
    counts = candidate["routes"]
    abi = candidate.get("abi", {})
    unused = [
        key
        for key in plan["members"]
        if not original["nodes"].get(symbol(key, targets[key]), {}).get("calls")
    ]
    if unused:
        raise CoverageError("Reference workload did not call selected regions", unused)
    if (
        set(abi) != set(plan["members"])
        or sum(abi.values()) != counts.get("crossings")
        or any(abi[k] < counts.get("native:" + k, 0) for k in abi)
    ):
        raise ValueError("Missing or inconsistent independent ABI call counts")
    if counts.get("native_failures") or any(k.startswith("original:") for k in counts):
        raise ValueError("Native failure or fallback during comparison")
    for key in plan["members"]:
        successful = set()
        hits = 0
        for obs, current in zip(
            candidate["observations"], candidate.get("success_by_call", [])
        ):
            if current.get(key, 0) > hits and obs.get("returns") is True:
                successful.add(obs["input_sha256"])
            hits = current.get(key, 0)
        if len(successful) < 2:
            raise CoverageError(
                "Too few successful inputs reaching native regions", [key]
            )
        name = symbol(key, targets[key])
        expected = original["nodes"].get(name, {}).get("calls", 0)
        retained = counts.get("retained:" + key, 0)
        if expected == 0 or counts.get("native:" + key, 0) + retained != expected:
            raise ValueError(
                f"Unverified native call coverage for {name} (expected {expected})"
            )
        if not retained and name in candidate.get("graph", {}).get("nodes", {}):
            raise ValueError(f"Selected function {name} still ran in Python")
    return check_requests(targets, original, plan, candidate)


class Challenge:
    """A frozen ordered workload. A failed execution is charged even when no response arrives."""

    def __init__(self, manifest, files, rows, survey, directory, targets):
        self.manifest, self.files, self.rows = manifest, files, rows
        self.reference = survey["observations"]
        self.graph = survey["graph"]
        self.directory = directory
        self.targets = targets

    def call(self, plan, mode, ledger, *, rows=None, **options):
        rows = self.rows if rows is None else rows
        if plan:
            options.update(candidate=str(self.directory.resolve()), plan=plan)
        record = dict(
            side="candidate" if plan else "original", mode=mode, planned_calls=len(rows)
        )
        ledger.append(record)
        start = perf_counter_ns()
        try:
            result = run(self.manifest, self.files, rows, mode, **options)
        finally:
            record["wall_ns"] = perf_counter_ns() - start
        record.update(
            {
                key: result[key]
                for key in (
                    "elapsed_ns",
                    "cpu_ns",
                    "abi",
                    "load_ns",
                    "attach_ns",
                    "dependency_ns",
                    "transitions",
                    "live_by_call",
                    "receivers_by_call",
                    "native_by_call",
                    "success_by_call",
                    "wire_bytes",
                    "routes",
                    "peak_rss_bytes",
                    "traced_peak_bytes",
                )
                if key in result
            }
        )
        if "graph" in result:
            record["python_by_request"] = result["graph"]["by_request"]
        record["observation_sha256"] = digest(canonical(result["observations"]))
        return result

    def minimize(self, plan, failure, ledger):
        """Reduce the prefix, then the first flat numeric list. Never shrink into matching errors."""
        i = next(i for i, r in enumerate(self.rows) if r["id"] == failure["id"])
        row = deepcopy(self.rows[i])
        attempts = []

        def reproduces(rows):
            if len(attempts) >= 24:
                return False
            attempts.append(1)
            try:
                a, b = (self.call(p, "shrink", ledger, rows=rows) for p in (None, plan))
            except (RuntimeError, ValueError):
                return False
            # Invalid inputs, unobserved values, and artifacts like a domain error
            # cannot replace the original disagreement.
            if any(
                o.get("raises") != r.get("raises")
                for o, r in zip(a["observations"], rows)
            ):
                return False
            diff = difference(a["observations"], b["observations"])
            return (
                diff is not None
                and diff["id"] == failure["id"]
                and diff["field"] == failure["field"]
                and diff["candidate"].get("raises")
                == failure["candidate"].get("raises")
                and diff["path"] == failure["path"]
                and _route_at(b, failure["id"]) == failure["route"]
                and bool(failure["route"])
            )

        prefix = self.rows[:i]
        if prefix and reproduces([row]):
            prefix = []
        else:
            size = len(prefix) // 2
            while size and len(attempts) < 12:
                for offset in range(0, len(prefix), size):
                    trial = prefix[:offset] + prefix[offset + size :]
                    if reproduces(trial + [row]):
                        prefix = trial
                        break
                size //= 2
        for j, arg in enumerate(row["args"]):
            if not isinstance(arg, list) or not arg:
                continue
            integers = all(type(x) is int and -(2**31) <= x < 2**31 for x in arg)
            if not integers and not all(type(x) is float for x in arg):
                continue

            def mismatch(xs):
                r = deepcopy(row)
                # The shared shrinker proposes simple binary64 literals.
                # Never change the integer domain while testing simplifications.
                r["args"][j] = list(map(int, xs)) if integers else xs
                return reproduces(prefix + [r])

            smaller, _ = _shrink(arg, mismatch, max(0, 23 - len(attempts)))
            row["args"][j] = list(map(int, smaller)) if integers else smaller
            break
        witness = prefix + [row]
        reproduced = reproduces(witness)
        return {"cases": witness, "attempts": len(attempts), "reproduced": reproduced}

    def test(self, plan, *, trials=5, shrink=True):
        ledger = []
        result = dict(executions=ledger, status="error")
        start = perf_counter_ns()
        try:
            for mode in ("profile", "memory"):
                candidate = self.call(plan, mode, ledger)
                mismatch = difference(self.reference, candidate["observations"])
                if mismatch:
                    result.update(status="incompatible", mismatch=mismatch)
                    mismatch["route"] = _route_at(candidate, mismatch["id"])
                    if shrink:
                        result["witness"] = self.minimize(plan, mismatch, ledger)
                    return result
                if mode == "profile":
                    result["still_python"] = candidate["graph"]["nodes"]
                    result["routes"] = candidate["routes"]
                retained = route_check(self.targets, self.graph, plan, candidate)
                if mode == "profile":
                    result["retained_requests"] = retained
            pairs = []
            result["pairs"] = pairs
            for i in range(trials):
                pair = {}
                for p in (None, plan) if i % 2 == 0 else (plan, None):
                    sample = self.call(p, "time", ledger)
                    mismatch = difference(self.reference, sample["observations"])
                    if mismatch:
                        if p:
                            result.update(status="incompatible", mismatch=mismatch)
                            return result
                        raise ValueError("Reference changed during timing")
                    if p:
                        route_check(self.targets, self.graph, plan, sample)
                    pair["candidate_cpu_ns" if p else "original_cpu_ns"] = sum(
                        sample["cpu_ns"]
                    )
                    pair["candidate_ns" if p else "original_ns"] = sum(
                        sample["elapsed_ns"]
                    )
                pairs.append(pair)
            result.update(summary=summary(pairs), status="compatible")
            result["metrics"] = metrics(ledger, self.rows)
            result["violations"] = violations(
                self.manifest.get("performance", {}),
                result["summary"],
                result["metrics"],
            )
        except CoverageError as exc:
            result.update(
                status="incomplete", coverage_gaps=exc.members, error=str(exc)
            )
        except (RuntimeError, ValueError, OSError) as exc:
            result["error"] = str(exc)
        finally:
            result["wall_ns"] = perf_counter_ns() - start
        return result


def metrics(ledger, rows):
    """Retain regressions hidden by an aggregate dominated by a single large call."""
    from statistics import median

    result = {}
    groups = {}
    for side in ("original", "candidate"):
        records = [x for x in ledger if x["side"] == side and x["mode"] == "time"]
        groups[side] = records
        samples = [sum(x["elapsed_ns"]) for x in records]
        rss = [x["peak_rss_bytes"] for x in records if x["peak_rss_bytes"] is not None]
        result[side] = dict(
            calls_per_second=len(rows) * 1e9 / median(samples),
            peak_rss_bytes=max(rss) if rss else None,
            median_worker_ns=median(x["wall_ns"] for x in records),
            median_load_ns=median(x["load_ns"] for x in records),
            median_attach_ns=median(x["attach_ns"] for x in records),
        )
    result["calls"] = []
    for i, row in enumerate(rows):
        a = [x["elapsed_ns"][i] for x in groups["original"]]
        b = [x["elapsed_ns"][i] for x in groups["candidate"]]
        result["calls"].append(
            dict(
                id=row["id"],
                original_ns=median(a),
                candidate_ns=median(b),
                speedup=median(x / max(1, y) for x, y in zip(a, b)),
            )
        )
    return result
