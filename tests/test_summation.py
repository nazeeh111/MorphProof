from __future__ import annotations

import importlib
from itertools import product
import math
import shutil
import sys

import pytest

from morphproof.app.bindings import Router
from morphproof.app.build import compile_source
from morphproof.app.lower import emit, generate
from morphproof.app.spec import observed


@pytest.mark.skipif(
    not shutil.which("rustc")
    or sys.implementation.name != "cpython"
    or sys.version_info[:2] > (3, 14),
    reason="needs rustc and CPython 3.10–3.14",
)
def test_sum_model(tmp_path, monkeypatch):
    src = b"""
def total(xs):
    return sum(xs)

def average(xs):
    return sum(xs) / len(xs)

def guarded(xs):
    if not xs:
        raise ValueError("empty")
    return sum(xs) / len(xs)

def high(xs):
    if not xs:
        return float("-inf")
    result = xs[0]
    for x in xs[1:]:
        result = max(result,x)
    return result
"""
    file = tmp_path / "mp_builtin_sum.py"
    file.write_bytes(src)
    directory = tmp_path / "built"
    targets, errors = emit(directory, {}, {file.name: src})
    assert len(targets) == 4 and not errors
    compile_source(directory)
    monkeypatch.syspath_prepend(str(tmp_path))
    mod = importlib.import_module("mp_builtin_sum")
    plan = dict(members=list(targets), state="none", transfer="pack", batch=0)
    with Router(directory, plan):
        assert type(mod.total([])) is int and mod.total([]) == 0
        with pytest.raises(ZeroDivisionError, match="^division by zero$"):
            mod.average([])
        alphabet = [
            0.0,
            -0.0,
            1.0,
            -1.0,
            1e16,
            -1e16,
            1e308,
            -1e308,
            math.nan,
            math.inf,
            -math.inf,
            5e-324,
        ]
        with pytest.raises(ValueError, match="empty"):
            mod.guarded([])
        assert mod.high([]) == -math.inf
        for xs in product(alphabet, repeat=3):
            values = list(xs)
            assert observed(mod.high(values)) == observed(max(values))
            assert observed(mod.guarded(values)) == observed(sum(values) / len(values))
            assert observed(mod.total(values)) == observed(sum(values))
            assert observed(mod.average(values)) == observed(sum(values) / len(values))
    sys.modules.pop("mp_builtin_sum")


def test_no_mixed_sum_or_shadowed_names():
    for source in [
        "def wrong(sum): return sum(sum)",
        "def f(xs): return sum(xs, 0)",
        "sum = list\\ndef f(xs): return sum(xs)",
        "def f(xs): return sum(xs)/3.0",
    ]:
        _, targets, declined = generate(
            {}, {"script.py": source.replace("\\n", "\n").encode()}
        )
        assert not targets and declined
