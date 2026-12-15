"""Reuse the ordered binary64 compiler behind a small slice ABI."""

from __future__ import annotations

import ast
from copy import deepcopy

from ..transform import _Lower, _rust_string, UnsupportedSource

RUST_NUMERIC = """
fn mp_div(a: f64, b: f64) -> Result<f64, i32> {
    if b == 0.0 { return Err(1); }
    Ok(a / b)
}
fn mp_index(values: &[f64], index: i64) -> Result<f64, i32> {
    let n = values.len() as i64;
    let i = if index < 0 { n + index } else { index };
    if i < 0 || i >= n { return Err(2); }
    Ok(values[i as usize])
}
fn mp_slice(values: &[f64], start: Option<i64>, stop: Option<i64>) -> &[f64] {
    let n = values.len() as i64;
    let bound = |i: i64| if i < 0 { (n + i).max(0) } else { i.min(n) };
    let a = start.map(bound).unwrap_or(0) as usize;
    let b = stop.map(bound).unwrap_or(n) as usize;
    &values[a..b.max(a)]
}
"""


def statements(node):
    return node.body[1:] if ast.get_docstring(node) is not None else node.body


def single_return(node):
    body = statements(node)
    return body[0].value if len(body) == 1 and isinstance(body[0], ast.Return) else None


def composition(node, parameter):
    arg = single_return(node)
    calls = []
    while (
        isinstance(arg, ast.Call)
        and isinstance(arg.func, ast.Name)
        and not arg.keywords
        and len(arg.args) == 1
    ):
        calls.append(arg.func.id)
        arg = arg.args[0]
    if (
        isinstance(arg, ast.Name)
        and arg.id == parameter
        and len(calls) >= 2
        and parameter not in calls
    ):
        return calls[::-1]
    return []


class ArrayOps(ast.NodeTransformer):
    """The caller attests np is NumPy. Only elementwise operations, no broadcasting."""

    def visit_Call(self, node):
        if (
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "np"
            and len(node.args) == 1
            and not node.keywords
        ):
            arg = self.visit(node.args[0])
            if node.func.attr == "square":
                return ast.copy_location(ast.BinOp(arg, ast.Mult(), arg), node)
            if node.func.attr in ("abs", "absolute"):
                return ast.copy_location(
                    ast.Call(ast.Name("abs", ast.Load()), [arg], []), node
                )
        return self.generic_visit(node)


def mapping(node, parameter, array):
    expr = single_return(node)
    if array:
        if (
            expr is None
            or isinstance(expr, ast.Name)
            or parameter in ("np", "abs")
            or not any(
                isinstance(n, ast.Name) and n.id == parameter for n in ast.walk(expr)
            )
            or sum(1 for n in ast.walk(expr) if isinstance(n, ast.Call)) > 8
        ):
            raise UnsupportedSource("Expected an elementwise float64 array expression")
        expr = ArrayOps().visit(deepcopy(expr))
        item = parameter
    else:
        if not isinstance(expr, ast.ListComp) or len(expr.generators) != 1:
            raise UnsupportedSource("Expected one list comprehension")
        loop = expr.generators[0]
        if (
            loop.ifs
            or loop.is_async
            or not isinstance(loop.target, ast.Name)
            or not isinstance(loop.iter, ast.Name)
            or loop.iter.id != parameter
            or loop.target.id == parameter
        ):
            raise UnsupportedSource("Map must iterate the input once without filtering")
        item, expr = loop.target.id, expr.elt
        if any(isinstance(n, ast.Name) and n.id == parameter for n in ast.walk(expr)):
            raise UnsupportedSource("A chunkable map cannot depend on the whole input")
    # No operation here may throw on a valid input. This permits fusion across
    # a materialization boundary without changing the order of observable failures.
    if any(
        isinstance(x, (ast.Div, ast.Subscript))
        or (
            isinstance(x, ast.Call)
            and (not isinstance(x.func, ast.Name) or x.func.id != "abs")
        )
        for x in ast.walk(expr)
    ):
        raise UnsupportedSource("A fused map must be total and elementwise")
    compiler = _Lower(node, "" if array else parameter)
    code, typ = compiler.expr(expr, {item})
    if typ != "float":
        raise UnsupportedSource("A floating-point map must return floats")
    return compiler.local(item), code


def export(symbol, scalar, state_size=0):
    call = (
        f"*output = {symbol}_compute(values, registers)?;"
        if state_size
        else f"*output = {symbol}_compute(values)?;"
        if scalar
        else f"{symbol}_compute(values, output);"
    )
    setup = (
        "let output = unsafe { &mut *out };"
        if scalar
        else "let output = unsafe { std::slice::from_raw_parts_mut(out, len) };"
    )
    if state_size:
        setup += f"\nlet registers = unsafe {{ std::slice::from_raw_parts_mut(state, {state_size}) }};"
    return f"""
/// # Safety
/// Input and output are disjoint live, aligned buffers of the declared length.
/// A scalar result needs one slot. Nonempty state is exclusively owned by the caller.
#[no_mangle]
pub unsafe extern "C" fn {symbol}(input: *const f64, len: usize, out: *mut f64, state: *mut f64) -> i32 {{
    guarded(|| {{
        let values = unsafe {{ std::slice::from_raw_parts(input, len) }};
        {setup}
        {call}
        Ok(())
    }})
}}
"""


class Registers(ast.NodeTransformer):
    def __init__(self, fields):
        self.fields = fields

    def visit_Attribute(self, node):
        if not (
            isinstance(node.value, ast.Name)
            and node.value.id == "self"
            and node.attr in self.fields
        ):
            raise UnsupportedSource(
                "Only declared scalar fields can be read or updated"
            )
        return ast.copy_location(
            ast.Name(id="_mp_register_" + node.attr, ctx=node.ctx), node
        )


class Reduction(_Lower):
    def __init__(self, node, parameter, fields, chain):
        super().__init__(node, parameter)
        self.fields = fields
        self.chain = chain

    def local(self, name):
        if name.startswith("_mp_register_"):
            return f"registers[{self.fields.index(name[len('_mp_register_') :])}]"
        return super().local(name)

    def condition(self, node, assigned):
        if isinstance(node, ast.Name) and node.id == self.parameter:
            return "(!values.is_empty())"
        return super().condition(node, assigned)

    def expr(self, node, assigned):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and not node.keywords
        ):
            name = node.func.id
            if name in ("max", "min", "float") and (
                name == self.parameter or name in self.shadowed
            ):
                self.fail(node, "Shadowed numerical builtin")
            if name in ("max", "min") and len(node.args) == 2:
                left, lt = self.expr(node.args[0], assigned)
                right, rt = self.expr(node.args[1], assigned)
                if lt != "float" or rt != "float":
                    self.fail(node, "Use float operands for min or max")
                comparison = "<" if name == "min" else ">"
                # Ties, including opposite signed zeros, keep the first operand.
                return (
                    f"({{ let a = {left}; let b = {right}; if b {comparison} a {{ b }} else {{ a }} }})",
                    "float",
                )
            if (
                name == "float"
                and len(node.args) == 1
                and isinstance(node.args[0], ast.Constant)
            ):
                if node.args[0].value in ("inf", "+inf", "-inf"):
                    return (
                        "f64::NEG_INFINITY"
                        if node.args[0].value == "-inf"
                        else "f64::INFINITY"
                    ), "float"
        return super().expr(node, assigned)

    def iterable(self, node):
        if self.chain:
            if not isinstance(node, ast.Name) or node.id != self.parameter:
                self.fail(node, "Fused reduction needs a full, ordered traversal")
            return super().iterable(node) + f".map(|x| {self.chain})"
        return super().iterable(node)


def reduction(node, parameter, symbol, fields=(), chain=""):
    node = deepcopy(node)
    if any(
        isinstance(n, ast.Name) and n.id.startswith("_mp_register_")
        for n in ast.walk(node)
    ):
        raise UnsupportedSource("Reserved register name")
    if fields:
        if any(
            isinstance(n, ast.Name) and n.id == "self" and isinstance(n.ctx, ast.Store)
            for n in ast.walk(node)
        ):
            raise UnsupportedSource("Cannot rebind the state receiver")
        node = Registers(fields).visit(node)
    if chain and any(
        isinstance(x, ast.Subscript) for s in statements(node) for x in ast.walk(s)
    ):
        raise UnsupportedSource("Indexed reductions cannot fuse")
    compiler = Reduction(node, parameter, fields, chain)
    body, _, terminal = compiler.block(node.body, {"_mp_register_" + f for f in fields})
    if not terminal:
        raise UnsupportedSource("All paths must return a float or raise")
    locals_ = "\n".join(
        f"let mut {compiler.local(n)}: f64;"
        for n in sorted(compiler.locals)
        if not n.startswith("_mp_register_")
    )
    errors = {
        "1": ["ZeroDivisionError", "float division by zero"],
        "2": ["IndexError", "list index out of range"],
    }
    for exc in ast.walk(node):
        if not isinstance(exc, ast.Raise):
            continue
        call = exc.exc
        number = len(errors) + 1
        name, msg = call.func.id, call.args[0].value
        errors[str(number)] = [name, msg]
        body = body.replace(
            f"pyo3::exceptions::Py{name}::new_err({_rust_string(msg)})", str(number)
        )
    registers = ", registers: &mut [f64]" if fields else ""
    return (
        f"""
fn {symbol}_compute(values: &[f64]{registers}) -> Result<f64, i32> {{
    {locals_}
    {body}
}}
"""
        + export(symbol, True, len(fields)),
        errors,
    )


def map_body(symbol, item, code):
    return f"""
fn {symbol}_compute(values: &[f64], output: &mut [f64]) {{
    for ({item}, slot) in values.iter().copied().zip(output.iter_mut()) {{
        *slot = {code};
    }}
}}
""" + export(symbol, False)


def numeric(node, kind, params, symbol):
    parameter = params[0]
    if kind == "auto":
        kind = "map" if isinstance(single_return(node), ast.ListComp) else "reduce"
    if kind in ("map", "array"):
        item, code = mapping(node, parameter, kind == "array")
        body = map_body(symbol, item, code)
        return body, dict(kind=kind, params=params, chunkable=True, scalar=False)
    if kind == "reduce":
        body, errors = reduction(node, parameter, symbol)
        return body, dict(kind=kind, params=params, scalar=True, errors=errors)
    raise UnsupportedSource(f"Unknown numerical lowering {kind}")


def compose_maps(steps, array, functions, targets):
    expr = "x"
    for key in steps:
        meta = targets[key]
        if meta["kind"] != ("array" if array else "map"):
            raise UnsupportedSource("Mixed array/list stages or nonterminal reduction")
        item, code = mapping(functions[key], meta["params"][0], array)
        # A closure binds each intermediate exactly once, also for x * x.
        expr = f"(|{item}: f64| {code})({expr})"
    return expr


def fuse(node, params, symbol, steps, functions, targets):
    if len(steps) > 16 or any(k not in targets for k in steps):
        raise UnsupportedSource(
            "A pipeline needs 2–16 translated stages in the same module"
        )
    scalar = targets[steps[-1]]["kind"] == "reduce"
    array = targets[steps[0]]["kind"] == "array"
    expr = compose_maps(steps[:-1] if scalar else steps, array, functions, targets)
    if scalar:
        if array:
            raise UnsupportedSource(
                "Array reductions require a separate rounding contract"
            )
        last = steps[-1]
        body, errors = reduction(
            functions[last], targets[last]["params"][0], symbol, chain=expr
        )
    else:
        body, errors = map_body(symbol, "x", expr), {}
    return body, dict(
        kind="array" if array else "pipeline",
        params=params,
        covers=steps,
        scalar=scalar,
        chunkable=not scalar,
        errors=errors,
    )


def state_machine(node, symbol, signature):
    body = statements(node)
    if (
        node.bases
        or node.keywords
        or node.decorator_list
        or len(body) != 2
        or not all(isinstance(n, ast.FunctionDef) for n in body)
    ):
        raise UnsupportedSource("Use a plain class with just __init__ and update")
    init, update = body
    if (
        init.name != "__init__"
        or signature(init, 1) != ["self"]
        or update.name != "update"
        or signature(update, 2)[0] != "self"
    ):
        raise UnsupportedSource("Expected __init__(self) and update(self, values)")
    fields = []
    for stmt in statements(init):
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            raise UnsupportedSource("Expected literal state initialization")
        attr = stmt.targets[0]
        if not (
            isinstance(attr, ast.Attribute)
            and isinstance(attr.value, ast.Name)
            and attr.value.id == "self"
            and not attr.attr.startswith("__")
            and attr.attr != "update"
            and attr.attr not in fields
            and isinstance(stmt.value, ast.Constant)
            and type(stmt.value.value) is float
        ):
            raise UnsupportedSource(
                "Use distinct float state fields initialized to constants"
            )
        fields.append(attr.attr)
    if not 1 <= len(fields) <= 32:
        raise UnsupportedSource("State needs 1–32 binary64 registers")
    params = signature(update, 2)
    code, errors = reduction(update, params[1], symbol, fields=fields)
    return code, dict(
        kind="state", fields=fields, params=params, scalar=True, errors=errors
    )
