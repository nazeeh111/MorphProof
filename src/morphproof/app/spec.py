"""Strict input grammar shared by the planner, verifier and local workbench."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..contracts import unique_object
from ..worker import decode


def _bad_number(token):
    raise ValueError(f"Use a tagged float for {token}")


def loads(data):
    return json.loads(data, object_pairs_hook=unique_object, parse_constant=_bad_number)


def canonical(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    path = Path(path)
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, indent=2) + "\n"
    with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as f:
        f.write(payload)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def fields(obj, required, optional=()):
    if (
        not isinstance(obj, dict)
        or required - obj.keys()
        or obj.keys() - required - set(optional)
    ):
        raise ValueError(
            f"Expected object with {sorted(required)}, optional {sorted(optional)}"
        )


def source_file(root, name):
    if not isinstance(name, str) or not re.fullmatch(
        r"(?:[A-Za-z_][A-Za-z_0-9]*/)*[A-Za-z_][A-Za-z_0-9]*\.py", name
    ):
        raise ValueError("Source files must be relative Python module paths")
    path = root
    for part in name.split("/"):
        path = path / part
        if path.is_symlink():
            raise ValueError("Source symlinks are unsupported")
    if not path.is_file() or path.stat().st_size > 2**22:
        raise ValueError(f"Missing or oversized source {name}")
    return path


def module_path(target, files):
    if not isinstance(target, str) or not re.fullmatch(
        r"[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*:[a-zA-Z_]\w*", target
    ):
        raise ValueError("Expected module:callable")
    base = target.split(":")[0].replace(".", "/")
    matches = {base + ".py", base + "/__init__.py"} & files.keys()
    if len(matches) != 1:
        raise ValueError(f"Missing or ambiguous module for {target}")
    return matches.pop()


def application(path):
    path = Path(path).resolve()
    manifest = loads(path.read_bytes())
    fields(manifest, {"schema", "entry", "sources", "effects"}, {"regions"})
    if manifest["schema"] != "morphproof/application@1" or manifest["effects"] not in (
        "pure",
        "local",
    ):
        raise ValueError("Expected morphproof/application@1 with pure or local effects")
    names = manifest["sources"]
    if not isinstance(names, list) or not 1 <= len(names) <= 256:
        raise ValueError("Declare 1–256 sources")
    files = {}
    for name in names:
        data = source_file(path.parent, name).read_bytes()
        files[name] = data
    if len(names) != len(files):
        raise ValueError("Duplicate source file")
    module_path(manifest["entry"], files)
    regions = manifest.get("regions", {})
    if not isinstance(regions, dict):
        raise ValueError("Regions must map module:callable to a lowering")
    for target, kind in regions.items():
        module_path(target, files)
        if not isinstance(kind, str) or not kind:
            raise ValueError("Expected a region kind")
    hashes = {key: digest(value) for key, value in files.items()}
    return manifest, files, digest(canonical([manifest, hashes]))


def cases(path):
    rows = loads(Path(path).read_bytes())
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
        raise ValueError("Expected 1–10000 workload calls")
    seen = set()
    for row in rows:
        fields(row, {"id", "args"}, {"kwargs", "raises"})
        name = row["id"]
        if not isinstance(name, str) or not name or name in seen:
            raise ValueError("Case ids must be nonempty unique strings")
        if not isinstance(row["args"], list) or not isinstance(
            row.get("kwargs", {}), dict
        ):
            raise ValueError("Invalid args or kwargs")
        if "raises" in row:
            fields(row["raises"], {"type", "message"})
            if not all(type(x) is str for x in row["raises"].values()):
                raise ValueError("Expected exact exception type and message")
        seen.add(name)
    canonical(rows)  # reject out-of-range untagged floats
    return rows


def _materialize(value, previous):
    if type(value) is list:
        return [_materialize(v, previous) for v in value]
    if type(value) is not dict:
        return value
    if not any(k.startswith("$") for k in value):
        return {k: _materialize(v, previous) for k, v in value.items()}
    if set(value) == {"$alias"}:
        i = value["$alias"]
        if type(i) is not int or not 0 <= i < len(previous):
            raise ValueError("An alias must reference an earlier positional argument")
        return previous[i]
    if set(value) == {"$float"} and value["$float"] in ("nan", "+inf", "-inf"):
        return decode(value)
    if set(value) in ({"$bytes"}, {"$bytearray"}):
        raw = base64.b64decode(next(iter(value.values())), validate=True)
        return bytearray(raw) if "$bytearray" in value else raw
    if "$f64" in value or "$list" in value:
        key = "$f64" if "$f64" in value else "$list"
        fields(value, {key}, {"repeat"})
        xs, count = _materialize(value[key], previous), value.get("repeat", 1)
        if (
            not isinstance(xs, list)
            or not all(type(x) is float for x in xs)
            or type(count) is not int
            or not 1 <= count <= 1000000
            or len(xs) * count > 2000000
        ):
            raise ValueError("Expected a bounded sequence of floats")
        if key == "$list":
            return xs * count
        import numpy as np

        return np.array(xs * count, dtype=np.float64)
    raise ValueError("Unknown input tag")


def arguments(row):
    args = []
    for value in row["args"]:
        args.append(_materialize(value, args))
    kwargs = {k: _materialize(v, args) for k, v in row.get("kwargs", {}).items()}
    return args, kwargs


def observed(value, owners=None):
    """Typed object graph in traversal order. Identity concerns mutable data, not scalar boxes."""
    owners = [] if owners is None else owners
    previous = {id(x): i for i, x in enumerate(owners)}
    memo = {}
    arrays = []

    def visit(x):
        t = type(x)
        if x is None or t in (str, bool, int):
            return [t.__name__, x]
        if t is float:
            return ["float", x.hex() if not math.isnan(x) else "nan"]
        if t is bytes:
            return ["bytes", len(x), digest(x)]
        if id(x) in memo:
            return ["ref", memo[id(x)]]
        index = memo[id(x)] = previous.get(id(x), len(owners))
        if index == len(owners):
            owners.append(x)
        if t in (list, tuple):
            return [t.__name__, index, [visit(item) for item in x]]
        if t is dict:
            return ["dict", index, [[visit(k), visit(v)] for k, v in x.items()]]
        if t is bytearray:
            return ["bytearray", index, len(x), digest(x)]
        if t.__module__ == "numpy":
            import numpy as np

            if t is np.ndarray and x.dtype == np.dtype("float64") and x.ndim == 1:
                shares = [j for j, other in arrays if np.shares_memory(x, other)]
                arrays.append((index, x))
                normalized = x.copy()
                normalized[np.isnan(normalized)] = np.nan
                return [
                    "ndarray:f64",
                    index,
                    x.size,
                    x.strides[0],
                    bool(x.flags.writeable),
                    shares,
                    digest(normalized.astype("<f8", copy=False).tobytes()),
                ]
        raise TypeError(f"Unobservable object {t.__module__}.{t.__qualname__}")

    return visit(value)
