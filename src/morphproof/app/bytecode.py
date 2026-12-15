"""Restricted lowering for ordered in-place byte transforms."""

from __future__ import annotations

import ast

from ..transform import UnsupportedSource


class ByteLoop:
    """One stride, two equally sized bytearrays, output aliases the first one."""

    def __init__(self, node):
        self.node = node
        self.stride, self.source, self.previous, self.output = (
            a.arg for a in node.args.args
        )
        self.locals = set()
        self.induction = None

    def error(self, node):
        raise UnsupportedSource(
            f"{self.node.name}:{node.lineno}: unsupported byte operation {ast.unparse(node)[:72]}"
        )

    def expr(self, node):
        if isinstance(node, ast.Name):
            if node.id == self.stride:
                return "stride"
            if node.id in self.locals:
                return "v_" + node.id
        if (
            isinstance(node, ast.Constant)
            and type(node.value) is int
            and 0 <= node.value <= 65535
        ):
            return f"{node.value}_i64"
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return f"(-{self.expr(node.operand)})"
        if isinstance(node, ast.BinOp):
            op = {ast.Add: "+", ast.Sub: "-", ast.RShift: ">>", ast.BitAnd: "&"}.get(
                type(node.op)
            )
            if not op:
                self.error(node)
            if op == ">>" and not (
                isinstance(node.right, ast.Constant)
                and type(node.right.value) is int
                and 0 <= node.right.value <= 62
            ):
                self.error(node)
            return f"({self.expr(node.left)} {op} {self.expr(node.right)})"
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            buffer = {
                self.previous: "previous",
                self.source: "row",
                self.output: "row",
            }.get(node.value.id)
            if buffer:
                return f"read_byte({buffer}, {self.expr(node.slice)})"
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "abs"
            and not node.keywords
            and len(node.args) == 1
        ):
            return f"({self.expr(node.args[0])}).abs()"
        self.error(node)

    def test(self, node):
        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            op = " && " if isinstance(node.op, ast.And) else " || "
            return "(" + op.join(self.test(v) for v in node.values) + ")"
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            op = {
                ast.Lt: "<",
                ast.LtE: "<=",
                ast.Gt: ">",
                ast.GtE: ">=",
                ast.Eq: "==",
                ast.NotEq: "!=",
            }.get(type(node.ops[0]))
            if op:
                return f"({self.expr(node.left)} {op} {self.expr(node.comparators[0])})"
        self.error(node)

    def local(self, target):
        if not isinstance(target, ast.Name) or target.id in {
            self.stride,
            self.source,
            self.output,
            self.previous,
            self.induction,
            "len",
            "abs",
            "range",
        }:
            self.error(target)
        self.locals.add(target.id)
        return "v_" + target.id

    def stmt(self, node):
        if isinstance(node, ast.Assign):
            right = self.expr(node.value)
            if len(node.targets) == 1 and isinstance(node.targets[0], ast.Subscript):
                target = node.targets[0]
                if not (
                    isinstance(target.value, ast.Name)
                    and target.value.id == self.output
                    and isinstance(target.slice, ast.Name)
                    and target.slice.id == self.induction
                    and isinstance(node.value, ast.BinOp)
                    and isinstance(node.value.op, ast.BitAnd)
                    and isinstance(node.value.right, ast.Constant)
                    and node.value.right.value == 255
                ):
                    self.error(node)
                return f"row[v_{self.induction} as usize] = {right} as u8;"
            # Compute chained assignment once, before changing any target.
            names = [self.local(target) for target in node.targets]
            return "\n".join(
                [f"{names[0]} = {right};"]
                + [f"{name} = {names[0]};" for name in names[1:]]
            )
        if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Add):
            return f"{self.local(node.target)} += {self.expr(node.value)};"
        if isinstance(node, ast.If):
            condition = self.test(node.test)
            yes = "\n".join(self.stmt(stmt) for stmt in node.body)
            no = "\n".join(self.stmt(stmt) for stmt in node.orelse)
            return f"if {condition} {{\n{yes}\n}} else {{\n{no}\n}}"
        self.error(node)

    def lower(self, symbol):
        body = self.node.body[:]
        if ast.get_docstring(self.node) is not None:
            body.pop(0)
        if not body or not isinstance(body[-1], ast.For):
            self.error(self.node)
        loop = body.pop()
        init = [self.stmt(stmt) for stmt in body]
        allowed = [
            f"range(len({self.output}))",
            f"range({self.stride}, len({self.output}))",
        ]
        if (
            loop.orelse
            or not isinstance(loop.target, ast.Name)
            or ast.unparse(loop.iter) not in allowed
            or loop.target.id in self.locals
        ):
            self.error(loop)
        first = "0_i64" if len(loop.iter.args) == 1 else "stride"
        index = self.local(loop.target)
        self.induction = loop.target.id
        code = [self.stmt(stmt) for stmt in loop.body]
        declarations = [
            f"let mut v_{v}: i64;" for v in sorted(self.locals - {self.induction})
        ]
        before = "\n".join(declarations + init)
        inner = "\n".join(code)
        return f"""
fn {symbol}_row(stride: i64, row: &mut [u8], previous: &[u8]) {{
    {before}
    for {index} in {first}..row.len() as i64 {{
        {inner}
    }}
}}

/// # Safety
/// Caller holds two distinct live allocations for len bytes, with exclusive access to row.
#[no_mangle]
pub unsafe extern "C" fn {symbol}(stride: i64, row: *mut u8, previous: *const u8, len: usize) -> i32 {{
    guarded(|| {{
        let row = unsafe {{ std::slice::from_raw_parts_mut(row, len) }};
        let previous = unsafe {{ std::slice::from_raw_parts(previous, len) }};
        {symbol}_row(stride, row, previous);
        Ok(())
    }})
}}
"""
