"""Explicit hand-written kernels. The compiler owns the ABI and lifetime checks."""

from __future__ import annotations

import ast
from ..transform import UnsupportedSource


def grid(key, node, symbol, requested, signature):
    count = len(node.args.args)
    if count not in (1, 2):
        raise UnsupportedSource("Use a square boolean grid and optional width")
    names = signature(node, count)
    module = key.split(":")[0]
    called = {
        module + ":" + n.func.id
        for n in ast.walk(node)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    return (
        f"""
/// # Safety
/// The caller provides n*n packed bytes and one disjoint signed 64-bit output.
#[no_mangle]
pub unsafe extern "C" fn {symbol}(input: *const u8, n: usize, out: *mut i64) -> i32 {{
    guarded(|| {{
        let bytes = unsafe {{ std::slice::from_raw_parts(input, n * n) }};
        let score = provided::{node.name}(bytes, n);
        unsafe {{ *out = score; }}
        Ok(())
    }})
}}
""",
        dict(
            kind="grid",
            implementation="provided",
            params=names,
            covers=sorted(called & requested.keys()),
        ),
    )
