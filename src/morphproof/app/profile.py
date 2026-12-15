"""Inclusive and exclusive time and logical payload across observed Python calls."""

from __future__ import annotations

import inspect
import sys
import tracemalloc
from collections import defaultdict
from time import perf_counter_ns


def payload(x):
    """A transport model, not the size of a CPython heap object."""
    if x is None:
        return 0, 0
    t = type(x)
    if t in (bytes, bytearray):
        return len(x), 0
    if t is float or t is int:
        return 8, 0
    if t is bool:
        return 1, 0
    if t is list and x and type(x[0]) is list and x[0] and type(x[0][0]) is bool:
        return len(x) * len(x[0]), 0
    if t is str:
        return len(x.encode("utf-8", errors="surrogatepass")), 0
    if t in (list, tuple) and (not x or type(x[0]) in (float, int)):
        # First element is a proxy. Do not walk every list in the application profiler.
        return 8 * len(x), 0
    if t.__module__ == "numpy" and t.__name__ == "ndarray":
        return x.nbytes, 0
    return 0, 1


class Graph:
    def __init__(self, root, names, *, memory=False, monitor=None):
        self.monitor = monitor
        self.memory = memory
        self.local = {str(root / path) for path in names}
        self.stack = []
        self.nodes = defaultdict(lambda: {"calls": 0, "inclusive_ns": 0, "self_ns": 0})
        self.edges = defaultdict(
            lambda: {
                "calls": 0,
                "argument_bytes": 0,
                "result_bytes": 0,
                "unknown_objects": 0,
            }
        )
        self.cache = {}
        self.by_request = []

    def __call__(self, frame, event, result):
        if event not in ("call", "return"):
            return
        code = frame.f_code
        if self.monitor is not None:
            self.monitor(frame, event)
        if code.co_filename not in self.local:
            return
        now = perf_counter_ns()
        if event == "call":
            if code not in self.cache:
                symbol = getattr(code, "co_qualname", code.co_name)
                if not hasattr(code, "co_qualname") and "self" in frame.f_locals:
                    symbol = type(frame.f_locals["self"]).__qualname__ + "." + symbol
                self.cache[code] = f"{frame.f_globals['__name__']}:{symbol}"
            name = self.cache[code]
            parent = self.stack[-1][0] if self.stack else "<workload>"
            edge = self.edges[parent, name]
            edge["calls"] += 1
            self.nodes[name]["calls"] += 1
            hit = self.by_request[-1].setdefault(name, {"calls": 0})
            hit["calls"] += 1
            seen = set()
            # Generators send their yield value when suspended. A resumed frame
            # carries private locals which did not come from the caller.
            n = code.co_argcount + code.co_kwonlyargcount
            n += bool(code.co_flags & inspect.CO_VARARGS)
            n += bool(code.co_flags & inspect.CO_VARKEYWORDS)
            values = frame.f_locals
            if code.co_argcount in (1, 2):
                x = values.get(code.co_varnames[code.co_argcount - 1])
                if type(x) is list or (
                    type(x).__module__ == "numpy"
                    and type(x).__name__ == "ndarray"
                    and x.ndim == 1
                ):
                    if hit["calls"] == 1:
                        hit["items"] = len(x)
                    for batch in (32, 256):
                        key = f"batch_{batch}"
                        hit[key] = hit.get(key, 0) + max(
                            1, (len(x) + batch - 1) // batch
                        )
            for arg in code.co_varnames[:n]:
                if arg not in values:
                    continue
                x = values[arg]
                if id(x) in seen and type(x) not in (bool, int, float):
                    continue
                seen.add(id(x))
                size, unknown = payload(x)
                edge["argument_bytes"] += size
                edge["unknown_objects"] += unknown
            self.stack.append(
                [
                    name,
                    edge,
                    perf_counter_ns(),
                    0,
                    now,
                    tracemalloc.get_traced_memory()[0] if self.memory else 0,
                ]
            )
        else:
            name, edge, start, children, entered, allocated = self.stack.pop()
            if self.memory:
                delta = tracemalloc.get_traced_memory()[0] - allocated
                row = self.nodes[name]
                row["positive_delta_bytes"] = row.get("positive_delta_bytes", 0) + max(
                    delta, 0
                )
            elapsed = now - start
            self.nodes[name]["inclusive_ns"] += elapsed
            self.nodes[name]["self_ns"] += max(0, elapsed - children)
            size, unknown = payload(result)
            edge["result_bytes"] += size
            edge["unknown_objects"] += unknown
            if self.stack:
                self.stack[-1][3] += perf_counter_ns() - entered

    def __enter__(self):
        self.by_request.append({})
        sys.setprofile(self)
        return self

    def __exit__(self, *exc):
        sys.setprofile(None)

    def report(self):
        return {
            "nodes": dict(self.nodes),
            "by_request": self.by_request,
            "edges": [
                dict(caller=a, callee=b, **stats)
                for (a, b), stats in sorted(self.edges.items())
            ],
        }


def cuts(graph, limit=12, width=4):
    """Enumerate small connected regions and expose the crossings each would remove."""
    nodes, edges = graph["nodes"], graph["edges"]
    hot = set(sorted(nodes, key=lambda n: (-nodes[n]["self_ns"], n))[:limit])
    neighbors = {n: set() for n in hot}
    for e in edges:
        a, b = e["caller"], e["callee"]
        if a in hot and b in hot:
            neighbors[a].add(b)
            neighbors[b].add(a)
    groups = {frozenset([n]) for n in hot}
    for _ in range(width - 1):
        groups |= {
            g | {other}
            for g in groups
            for n in g
            for other in neighbors[n]
            if other not in g
        }
    ranked = []
    for group in groups:
        row = {
            "members": sorted(group),
            "self_ns": sum(nodes[n]["self_ns"] for n in group),
            "crossing_calls": 0,
            "crossing_bytes": 0,
            "internal_calls": 0,
            "internal_bytes": 0,
            "unknown_crossing_objects": 0,
        }
        for e in edges:
            incoming, outgoing = e["caller"] in group, e["callee"] in group
            if incoming or outgoing:
                key = "internal" if incoming and outgoing else "crossing"
                row[key + "_calls"] += e["calls"]
                row[key + "_bytes"] += e["argument_bytes"] + e["result_bytes"]
                if key == "crossing":
                    row["unknown_crossing_objects"] += e["unknown_objects"]
        ranked.append(row)
    return sorted(
        ranked, key=lambda r: (-r["self_ns"], r["crossing_bytes"], r["members"])
    )
