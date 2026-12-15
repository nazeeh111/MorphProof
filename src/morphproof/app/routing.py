"""Independent path checks shared with an exported application's offline replay."""

from __future__ import annotations


def symbol(key, meta):
    return key + ".update" if meta["kind"] == "state" else key


def check_requests(targets, original, plan, candidate, *, off=None):
    """Match native counter deltas to the reference calls for each request.

    A profiled candidate must also run the original exactly during the
    rollback interval. Timed workers use only the compiled counters.
    """
    expected = original.get("by_request")
    actual = candidate.get("native_by_call", [])
    graph = candidate.get("graph")
    calls = graph.get("by_request", []) if graph is not None else []
    n = len(candidate["observations"])
    if (
        not expected
        or len(expected) != n
        or len(actual) != n
        or (graph is not None and len(calls) != n)
        or (off is not None and graph is None)
    ):
        raise ValueError("Missing per-request execution evidence")
    before = {}
    members = set(plan["members"])
    for i, (reference, current) in enumerate(zip(expected, actual)):
        active = off is None or not (off[0] <= i < off[1])
        if set(current) - members:
            raise ValueError("Unexpected native symbol on a request")
        for key in members:
            meta = targets[key]
            name = symbol(key, meta)
            row = reference.get(name, {})
            logical = row.get("calls", 0)
            batch = plan.get("batch", 0) if meta.get("chunkable") else 0
            crossings = row.get(f"batch_{batch}", 0) if batch else logical
            if logical > crossings:
                raise ValueError(
                    f"Unknown batch size or missing input length for {name}"
                )
            wanted = crossings if active else 0
            delta = current.get(key, 0) - before.get(key, 0)
            if delta != wanted:
                raise ValueError(
                    f"Request {i + 1}: {name} crossed the ABI {delta} times, expected {wanted}"
                )
            if graph is not None:
                python = calls[i].get(name, {}).get("calls", 0)
                if python != (0 if active else logical):
                    raise ValueError(
                        f"Request {i + 1}: unexpected Python execution of {name}"
                    )
        before = current
    if before != candidate.get("abi"):
        raise ValueError("Final ABI counters differ from request history")


def live_transfer(result, keys, n):
    """Require a surviving instance and changing values on all three legs."""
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


def check_transfer(targets, plan, reference, candidate, n):
    """Require actual native → original → native execution without extra calls."""
    if n <= 0 or len(candidate["observations"]) != 3 * n:
        raise ValueError("Incomplete three-phase execution")
    check_requests(targets, reference["graph"], plan, candidate, off=(n, 2 * n))
    first = candidate["native_by_call"][n - 1]
    end = candidate["native_by_call"][-1]
    if set(first) != set(plan["members"]) or any(end[k] <= v for k, v in first.items()):
        raise ValueError("A selected region was unused before or after rollback")
    for key in plan["members"]:
        name = symbol(key, targets[key])
        if not any(
            row.get(name, {}).get("calls", 0)
            for row in reference["graph"]["by_request"][n : 2 * n]
        ):
            raise ValueError(f"Rollback did not exercise {name}")
    state = [
        targets[k].get("state_key", k)
        for k in plan["members"]
        if targets[k]["kind"] in ("state", "state-pipeline")
    ]
    if not live_transfer(candidate, state, n):
        raise ValueError(
            "State transfer needs a live, changing instance across both switches"
        )
