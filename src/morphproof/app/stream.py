"""Fuse pure preprocessing and one update while retaining the public registry API."""

from __future__ import annotations

import ast

from ..transform import UnsupportedSource
from .numeric import statements, compose_maps, reduction


def binding(stmt):
    if (
        isinstance(stmt, ast.Assign)
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
    ):
        return stmt.targets[0].id, stmt.value
    raise UnsupportedSource("Expected a single named binding in the stream entry")


def result_template(node, channel, instance, level, fields):
    """Only scalar returns and ordered string-keyed records of observable values."""
    if isinstance(node, ast.Name) and node.id == level:
        return None
    if not isinstance(node, ast.Dict):
        raise UnsupportedSource("Return the update result or a string-keyed record")
    output = []
    keys = set()
    for key, value in zip(node.keys, node.values):
        if (
            not isinstance(key, ast.Constant)
            or type(key.value) is not str
            or key.value in keys
        ):
            raise UnsupportedSource("Expected distinct literal string keys")
        keys.add(key.value)
        if isinstance(value, ast.Name) and value.id in (channel, level):
            output.append([key.value, "channel" if value.id == channel else "result"])
        elif (
            isinstance(value, ast.Attribute)
            and isinstance(value.value, ast.Name)
            and value.value.id == instance
            and value.attr in fields
        ):
            output.append([key.value, "field", value.attr])
        else:
            raise UnsupportedSource("Unsupported stream result expression")
    return output


def stream(key, node, symbol, signature, manifest, targets, functions):
    """Recognize a registry lookup and a single obj.update(map(samples)) call.

    The compiler verifies the entire host pattern. Do not execute the entry
    twice, replace public helper functions globally, or infer receiver types
    from a single trace.
    """
    channel, samples = signature(node, 2)
    module = key.split(":")[0]
    body = statements(node)
    create = bool(body and isinstance(body[0], ast.If))
    if not 2 <= len(body) - int(create) <= 3 or not isinstance(body[-1], ast.Return):
        raise UnsupportedSource("Expected registry lookup, update and return")
    instance, source = binding(body[int(create)])
    if not (
        isinstance(source, ast.Subscript)
        and isinstance(source.value, ast.Name)
        and isinstance(source.slice, ast.Name)
        and source.slice.id == channel
    ):
        raise UnsupportedSource("Expected a registry indexed by the channel")
    registry = source.value.id
    spec = manifest.get("state", {}).get(module + ":" + registry)
    if not spec:
        raise UnsupportedSource("Stream needs an explicit state registry")
    cls = spec["class"]
    state_key = module + ":" + cls
    state = targets.get(state_key, {})
    if state.get("kind") != "state" or state["fields"] != spec["fields"]:
        raise UnsupportedSource("Stream update needs a checked state implementation")
    if create:
        init = ast.parse(
            f"if {channel} not in {registry}:\n    {registry}[{channel}] = {cls}()"
        ).body[0]
        if ast.dump(body[0]) != ast.dump(init):
            raise UnsupportedSource(
                "Only plain missing-channel initialization is supported"
            )
    update = body[1 + int(create)]
    if isinstance(update, ast.Return):
        if update is not body[-1]:
            raise UnsupportedSource("No extra statements after the update return")
        level, call, output = None, update.value, None
    else:
        level, call = binding(update)
        output = result_template(
            body[-1].value, channel, instance, level, state["fields"]
        )
    if not (
        isinstance(call, ast.Call)
        and not call.keywords
        and len(call.args) == 1
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "update"
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == instance
    ):
        raise UnsupportedSource("Expected one update on the registered instance")
    pre = call.args[0]
    if not (
        isinstance(pre, ast.Call)
        and not pre.keywords
        and len(pre.args) == 1
        and isinstance(pre.func, ast.Name)
        and isinstance(pre.args[0], ast.Name)
        and pre.args[0].id == samples
    ):
        raise UnsupportedSource("Expected one pure map of the original samples")
    names = (channel, samples, instance, registry, cls, pre.func.id, level, node.name)
    if len(set(names)) != len(names):
        raise UnsupportedSource("Shadowed name in stream entry")
    map_key = module + ":" + pre.func.id
    prep = targets.get(map_key, {})
    if prep.get("kind") not in ("map", "pipeline") or prep.get("scalar"):
        raise UnsupportedSource("Expected a checked float list map or map pipeline")
    steps = prep.get("covers", [map_key])
    expr = compose_maps(steps, False, functions, targets)
    method = statements(functions[state_key])[1]
    fields = state["fields"]
    rust, errors = reduction(
        method, state["params"][1], symbol, fields=fields, chain=expr
    )
    return rust, dict(
        kind="state-pipeline",
        params=[channel, samples],
        scalar=True,
        errors=errors,
        fields=fields,
        state_key=state_key,
        covers=sorted({state_key, map_key, *steps}),
        host=dict(
            registry=registry,
            create=create,
            limit=spec["max_instances"],
            result=output,
        ),
    )
