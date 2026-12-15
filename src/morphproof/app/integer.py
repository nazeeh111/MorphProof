"""Explicit signed integer folds with a conservative no-overflow check."""

from __future__ import annotations

import ast
from typing import NamedTuple

from ..transform import UnsupportedSource
from .numeric import statements

MAX_LENGTH = 65536
INPUT_MAGNITUDE = 1 << 31
MAX_I64 = (1 << 63) - 1
BUILTINS = {"len", "range", "min", "max"}


def literal(node, value):
    return (
        isinstance(node, ast.Constant)
        and type(node.value) is int
        and node.value == value
    )


def name(node, key):
    return isinstance(node, ast.Name) and node.id == key


class Term(NamedTuple):
    """Absolute value <= carry * B + offset for the incoming register bound B."""

    code: str
    carry: int
    offset: int


class IntegerFold:
    def __init__(self, node, param):
        self.node = node
        self.values = param
        self.env = {}
        self.peak = 0
        self.item = self.index = None
        self.sequence = 0

    def reject(self, node, reason="unsupported integer expression"):
        raise UnsupportedSource(f"{self.node.name}:{node.lineno}: {reason}")

    def expr(self, node):
        term = self._expr(node)
        if term.carry > 1 or term.offset > MAX_I64:
            self.reject(node, "cannot bound integer intermediate in i64")
        self.peak = max(self.peak, term.offset)
        return term

    def _expr(self, node):
        if isinstance(node, ast.Name):
            if node.id == self.item:
                return Term("current", 0, INPUT_MAGNITUDE)
            if node.id in self.env:
                return self.env[node.id]
        if (
            isinstance(node, ast.Constant)
            and type(node.value) is int
            and 0 <= node.value <= MAX_I64
        ):
            return Term(f"{node.value}_i64", 0, node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            a = self.expr(node.operand)
            return Term(f"(-{a.code})", a.carry, a.offset)
        if isinstance(node, ast.Subscript) and name(node.value, self.values):
            sub = node.slice
            if name(sub, self.index):
                return Term("current", 0, INPUT_MAGNITUDE)
            if literal(sub, 0):
                return Term("i64::from(values[0])", 0, INPUT_MAGNITUDE)
            if (
                isinstance(sub, ast.UnaryOp)
                and isinstance(sub.op, ast.USub)
                and literal(sub.operand, 1)
            ):
                return Term("i64::from(values[values.len() - 1])", 0, INPUT_MAGNITUDE)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            a, b = self.expr(node.left), self.expr(node.right)
            op = "+" if isinstance(node.op, ast.Add) else "-"
            return Term(
                f"({a.code} {op} {b.code})", a.carry + b.carry, a.offset + b.offset
            )
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in ("min", "max")
            and len(node.args) == 2
            and not node.keywords
        ):
            a, b = map(self.expr, node.args)
            return Term(
                f"i64::{node.func.id}({a.code}, {b.code})",
                max(a.carry, b.carry),
                max(a.offset, b.offset),
            )
        self.reject(node)

    def variable(self, target):
        if (
            not isinstance(target, ast.Name)
            or not target.id.isascii()
            or target.id in (BUILTINS | {self.item, self.index, self.values})
        ):
            self.reject(target, "expected a fresh local or a writable accumulator")
        return target.id

    def assign(self, stmt):
        if isinstance(stmt, ast.Assign):
            targets = stmt.targets
            value = self.expr(stmt.value)
        elif isinstance(stmt, ast.AugAssign):
            targets = [stmt.target]
            value = self.expr(
                ast.copy_location(ast.BinOp(stmt.target, stmt.op, stmt.value), stmt)
            )
        else:
            self.reject(stmt, "expected integer assignment")
        lines = []
        rhs = value.code
        if len(targets) > 1:
            # A chained assignment evaluates the RHS once before the first store.
            self.sequence += 1
            rhs = f"assigned_{self.sequence}"
            lines.append(f"let {rhs} = {value.code};")
        for target in targets:
            key = self.variable(target)
            declaration = "" if key in self.env else "let mut "
            lines.append(f"{declaration}v_{key} = {rhs};")
            self.env[key] = Term("v_" + key, value.carry, value.offset)
        return "\n".join(lines)

    def iterator(self, loop):
        key = self.variable(loop.target)
        if loop.orelse or key in self.env:
            self.reject(loop, "use a fresh loop variable and no loop else")
        it = loop.iter
        if name(it, self.values):
            self.item = key
            return 0
        if isinstance(it, ast.Subscript) and name(it.value, self.values):
            sl = it.slice
            if (
                isinstance(sl, ast.Slice)
                and literal(sl.lower, 1)
                and sl.upper is sl.step is None
            ):
                self.item = key
                return 1
        if (
            isinstance(it, ast.Call)
            and name(it.func, "range")
            and not it.keywords
            and (len(it.args) == 1 or (len(it.args) == 2 and literal(it.args[0], 1)))
        ):
            stop = it.args[-1]
            if (
                isinstance(stop, ast.Call)
                and name(stop.func, "len")
                and not stop.keywords
                and len(stop.args) == 1
                and name(stop.args[0], self.values)
            ):
                self.index = key
                return len(it.args) - 1
        self.reject(loop, "expected iteration over the input, its tail, or its indices")

    def lower(self, symbol):
        body = statements(self.node)
        if (
            self.values in BUILTINS
            or len(body) < 2
            or not isinstance(body[-1], ast.Return)
            or body[-1].value is None
            or not isinstance(body[-2], ast.For)
        ):
            self.reject(
                self.node, "expected initialization, one integer loop and a return"
            )
        loop = body[-2]
        setup = "\n".join(self.assign(stmt) for stmt in body[:-2])
        start = self.iterator(loop)
        initial = max((term.offset for term in self.env.values()), default=0)
        # A loop body may add bounded inputs to a carried value, but may
        # not add two carried values. Track every intermediate, even one
        # overwritten before the end of the loop.
        incoming = {k: Term(v.code, 1, 0) for k, v in self.env.items()}
        self.env = incoming.copy()
        self.peak = 0
        updates = "\n".join(self.assign(stmt) for stmt in loop.body)
        limit = initial + (MAX_LENGTH - start) * self.peak
        if limit > MAX_I64:
            self.reject(loop, "cannot bound integer recurrence in i64")
        # The loop may run zero times. Locals assigned inside it are not
        # necessarily initialized after it.
        self.item = self.index = None
        self.env = {k: Term(v.code, 0, limit) for k, v in incoming.items()}
        returned = self.expr(body[-1].value)
        source = f"""
fn {symbol}_compute(values: &[i32]) -> i64 {{
    {setup}
    for &raw in &values[{start}..] {{
        let current = i64::from(raw);
        {updates}
    }}
    {returned.code}
}}

/// # Safety
/// The caller supplies a live aligned i32 input and a distinct writable i64 result.
#[no_mangle]
pub unsafe extern "C" fn {symbol}(input: *const i32, length: usize, out: *mut i64) -> i32 {{
    guarded(|| {{
        if !(1..={MAX_LENGTH}).contains(&length) {{ return Err(1); }}
        let values = unsafe {{ std::slice::from_raw_parts(input, length) }};
        let result = {symbol}_compute(values);
        unsafe {{ *out = result; }}
        Ok(())
    }})
}}
"""
        return source, dict(
            kind="int-reduce",
            params=[self.values],
            scalar=True,
            input="i32",
            output="i64",
            max_length=MAX_LENGTH,
            loop_abs_bound=limit,
            result_abs_bound=returned.offset,
        )
