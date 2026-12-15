"""Small search space, measured whole-program selection and explicit ablations."""

from __future__ import annotations

from collections import defaultdict
import itertools
import math
import statistics

from .spec import canonical, digest
from .routing import symbol


def label(plan):
    return digest(canonical(plan))[:12]


def alternatives(targets, graph):
    """Compare single regions, caller fusion, disjoint leaf sets and combinations."""
    nodes = graph["nodes"]
    hot = {key: nodes.get(symbol(key, meta), {}) for key, meta in targets.items()}
    seen = [k for k in targets if hot[k].get("calls", 0)]
    seen.sort(key=lambda k: -hot[k]["self_ns"])
    if not seen:
        return []
    seen = seen[:12]
    callers = defaultdict(set)
    for edge in graph["edges"]:
        callers[edge["callee"]].add(edge["caller"])
    groups = {(k,) for k in seen}
    # Connected through one tracked caller (e.g. sibling byte filters).
    for a, b in itertools.combinations(seen[:6], 2):
        if callers[a] & callers[b] or a in callers[b] or b in callers[a]:
            groups.add(tuple(sorted([a, b])))
    leaves = [k for k in seen if not targets[k].get("covers")]
    if leaves:
        groups.add(tuple(sorted(leaves)))
    for k in seen:
        covered = targets[k].get("covers")
        if covered:
            groups.add(
                tuple(sorted([k, *(leaf for leaf in leaves if leaf not in covered)]))
            )
    result = []
    for group in sorted(groups):
        # A fused caller absorbs these stages. Including their wrappers too
        # cannot account for the original call counts.
        if any(set(group) & set(targets[k].get("covers", ())) for k in group):
            continue
        kinds = {targets[k]["kind"] for k in group}
        owners = [
            targets[k].get("state_key", k)
            for k in group
            if targets[k]["kind"] in ("state", "state-pipeline")
        ]
        if len(set(owners)) != len(owners):
            continue
        transfers = ["borrow", "copy"] if kinds & {"byte-loop", "array"} else ["pack"]
        state = (
            ["resident", "host"] if kinds & {"state", "state-pipeline"} else ["none"]
        )
        batches = (
            [0, 256, 32] if any(targets[k].get("chunkable") for k in group) else [0]
        )
        for transfer, place, batch in itertools.product(transfers, state, batches):
            result.append(
                dict(members=list(group), transfer=transfer, state=place, batch=batch)
            )
    return result


def features(plan, targets, graph):
    """Normalized fractions limit the influence of noisy instrumented timings."""
    nodes = graph["nodes"]
    keys = set(plan["members"])
    names = {symbol(k, targets[k]) for k in keys}
    covered = {
        symbol(child, targets[child]) if child in targets else child
        for k in keys
        for child in targets[k].get("covers", [])
    }
    total = sum(d["self_ns"] for d in nodes.values()) or 1
    hot = sum(nodes[k]["self_ns"] for k in names | covered if k in nodes) / total
    calls = sum(nodes[k]["calls"] for k in names if k in nodes)
    total_calls = sum(node["calls"] for node in nodes.values()) or 1
    size = sum(
        e["argument_bytes"] + e["result_bytes"]
        for e in graph["edges"]
        if e["callee"] in names and e["caller"] not in names
    )
    return {
        "fraction": hot,
        "retained": sum(
            nodes[k].get("positive_delta_bytes", 0)
            for k in names | covered
            if k in nodes
        )
        / max(1, sum(n.get("positive_delta_bytes", 0) for n in nodes.values())),
        "frequency": calls / total_calls,
        "transfer": min(1, size / 1e6) if plan["transfer"] != "borrow" else 0,
        "fusion": float(bool(covered)),
        "resident": float(plan["state"] == "resident"),
        "chunked": float(plan["batch"] > 0),
        "width": len(keys) / max(len(targets), 1),
    }


def order(pending, targets, graph, attempts, strategy):
    """Nearest measured residuals correct a transparent cost prior within this run."""
    scored = []
    for plan in pending:
        f = features(plan, targets, graph)
        prior = (
            0.85 * f["fraction"]
            + 0.04 * f["retained"]
            - 0.15 * f["frequency"]
            - 0.20 * f["transfer"]
            + 0.03 * f["fusion"]
            + 0.02 * f["resident"]
            - 0.025 * f["chunked"]
        )
        weighted, mass = 0.0, 0.0
        if strategy in ("joint", "split", "no-batch", "copy", "host"):
            for trial in attempts:
                distance = sum((x - trial["features"][k]) ** 2 for k, x in f.items())
                weight = 1 / (0.15 + distance)
                speedup = trial.get("summary", {}).get("speedup")
                gain = max(-1, 1 - 1 / speedup) if speedup else -1
                weighted += weight * (gain - trial["prior"])
                mass += weight
        correction = weighted / (2 + mass)
        score = prior + correction
        if strategy in ("ranked-self", "ranked-outer"):
            signal = "self_ns" if strategy == "ranked-self" else "inclusive_ns"
            key = plan["members"][0]
            score = graph["nodes"][symbol(key, targets[key])][signal]
        scored.append(
            dict(
                plan=plan,
                prior=prior,
                adjustment=correction,
                score=score,
                features=f,
                id=label(plan),
            )
        )
    return sorted(scored, key=lambda r: (-r["score"], r["id"]))


def restrict(plans, strategy, targets, graph):
    if strategy in ("fixed", "joint"):
        return list(plans)
    if strategy in ("ranked-self", "ranked-outer"):
        return [p for p in plans if len(p["members"]) == 1]
    if strategy == "no-batch":
        return [p for p in plans if not p["batch"]]
    if strategy == "copy":
        return [p for p in plans if p["transfer"] != "borrow"]
    if strategy == "host":
        return [p for p in plans if p["state"] != "resident"]
    if strategy == "split":
        return [
            p for p in plans if not any(targets[k].get("covers") for k in p["members"])
        ]
    if strategy in ("hottest", "outermost"):
        key = "self_ns" if strategy == "hottest" else "inclusive_ns"
        singles = [p for p in plans if len(p["members"]) == 1]

        def value(plan):
            k = plan["members"][0]
            return graph["nodes"][symbol(k, targets[k])][key]

        return sorted(singles, key=value, reverse=True)[:1]
    if strategy == "original":
        return []
    raise ValueError("Unknown strategy")


def summary(pairs):
    """Use the paired criterion adapted from Rust Anything's MIT batch sweep."""
    if not pairs or any(
        not (p["original_ns"] > 0 and p["candidate_ns"] > 0) for p in pairs
    ):
        raise ValueError("Expected positive timings")
    ratios = [p["original_ns"] / p["candidate_ns"] for p in pairs]
    cpu_speedup = statistics.median(
        p["original_cpu_ns"] / max(1, p["candidate_cpu_ns"]) for p in pairs
    )
    wins = sum(v > 1 for v in ratios)
    speedup = statistics.median(ratios)
    medians = {
        k: statistics.median(p[k] for p in pairs)
        for k in ("original_ns", "candidate_ns")
    }
    return dict(
        **medians,
        speedup=speedup,
        cpu_speedup=cpu_speedup,
        paired_wins=wins,
        trials=len(pairs),
        useful=cpu_speedup >= 1.05
        and len(pairs) >= 5
        and wins >= math.ceil(0.8 * len(pairs))
        and speedup >= 1.05,
    )


def choose(attempts):
    eligible = [
        row
        for row in attempts
        if row["status"] == "compatible" and row.get("summary", {}).get("useful")
    ]
    if not eligible:
        return None
    return min(
        eligible,
        key=lambda a: (
            a["summary"]["candidate_ns"],
            len(a["plan"]["members"]),
            a["id"],
        ),
    )
