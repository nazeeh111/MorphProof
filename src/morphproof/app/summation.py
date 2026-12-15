"""A small, version-bound model of CPython's homogeneous built-in float sum."""

from __future__ import annotations

import ast
import sys

from ..transform import UnsupportedSource
from .numeric import export, statements


def builtin(node, parameter, symbol):
    body = statements(node)
    error = None
    if len(body) == 2 and isinstance(body[0], ast.If):
        guard = body[0]
        if (
            guard.orelse
            or ast.unparse(guard.test)
            not in (
                f"not {parameter}",
                f"len({parameter}) == 0",
                f"not len({parameter})",
            )
            or len(guard.body) != 1
            or not isinstance(guard.body[0], ast.Raise)
            or guard.body[0].cause is not None
        ):
            return None
        exc = guard.body[0].exc
        if not (
            isinstance(exc, ast.Call)
            and isinstance(exc.func, ast.Name)
            and exc.func.id
            in (
                "ValueError",
                "ZeroDivisionError",
                "IndexError",
                "OverflowError",
                "TypeError",
            )
            and exc.func.id != parameter
            and not exc.keywords
            and len(exc.args) == 1
            and isinstance(exc.args[0], ast.Constant)
            and type(exc.args[0].value) is str
        ):
            return None
        error = [exc.func.id, exc.args[0].value]
        body = body[1:]
    if len(body) != 1 or not isinstance(body[0], ast.Return):
        return None
    expr = body[0].value
    average = isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Div)
    call = expr.left if average else expr
    if not (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "sum"
        and len(call.args) == 1
        and not call.keywords
        and isinstance(call.args[0], ast.Name)
        and call.args[0].id == parameter
    ):
        return None
    if average and ast.unparse(expr.right) != f"len({parameter})":
        return None
    if (
        parameter in ("sum", "len")
        or sys.implementation.name != "cpython"
        or not (3, 10) <= sys.version_info[:2] <= (3, 14)
    ):
        raise UnsupportedSource(
            "Built-in sum needs unshadowed CPython 3.10–3.14 semantics"
        )
    compensated = sys.version_info[:2] >= (3, 12)
    if compensated:
        # Neumaier, 1974 (doi:10.1002/zamm.19740540106). Preserve evaluation
        # order and omit nonfinite corrections and exact zero corrections.
        algorithm = """
    let mut correction = 0.0_f64;
    for &term in values {
        let combined = total + term;
        let tail = if total.abs() >= term.abs() {
            (total - combined) + term
        } else {
            (term - combined) + total
        };
        correction += tail;
        total = combined;
    }
    if correction.is_finite() && correction != 0.0 {
        total += correction;
    }
"""
    else:
        algorithm = """
    for &term in values {
        total += term;
    }
"""
    if error:
        algorithm = "if values.is_empty() { return Err(1); }\n" + algorithm
    result = "Ok(total)"
    if average:
        result = """if values.is_empty() {
        return Err(1);
    }
    Ok(total / values.len() as f64)"""
    code = f"""
fn {symbol}_compute(values: &[f64]) -> Result<f64, i32> {{
    let mut total = 0.0_f64;
    {algorithm}
    {result}
}}
""" + export(symbol, True)
    meta = dict(
        kind="reduce",
        params=[parameter],
        scalar=True,
        empty_int=not average,
        compensated=compensated,
        errors={"1": error or ["ZeroDivisionError", "division by zero"]},
    )
    return code, meta
