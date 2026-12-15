from __future__ import annotations

from importlib import import_module
from itertools import product
from pathlib import Path
import shutil
import sys

import pytest

from morphproof.app.bindings import DomainError, Router
from morphproof.app.build import compile_source
from morphproof.app.challenge import Challenge, difference, route_check
from morphproof.app.lower import emit, generate
from morphproof.app.spec import application, arguments, cases
from morphproof.app.survey import collect, run


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "subarray"
native = pytest.mark.skipif(not shutil.which("rustc"), reason="needs rustc")


def packed(targets):
    return dict(members=list(targets), transfer="pack", state="none", batch=0)


@native
def test_kadane_and_other_folds(tmp_path, monkeypatch):
    m, files, _ = application(EXAMPLE / "application.json")
    extra = b"""
def total(xs):
    a = 0
    for x in xs:
        a += x
    return a

def span(xs):
    low = high = xs[-1]
    for i in range(len(xs)):
        found = xs[i]
        high = max(high,found)
        low = min(low,found)
    return high - low

def chained(xs):
    a = b = xs[0]
    for n in xs[1:]:
        a = b = a - n
    return -b
"""
    src = files["subject.py"] + extra
    path = tmp_path / "mp_int_example.py"
    path.write_bytes(src)
    keys = ("max_subarray", "total", "span", "chained")
    m["regions"] = {"mp_int_example:" + k: "int-reduce" for k in keys}
    directory = tmp_path / "compiled"
    targets, errors = emit(directory, m, {path.name: src})
    assert len(targets) == len(keys) and not errors
    assert targets["mp_int_example:max_subarray"]["loop_abs_bound"] == 2**47
    compile_source(directory)
    monkeypatch.syspath_prepend(str(tmp_path))
    mod = import_module(path.stem)
    original = mod.max_subarray
    router = Router(directory, packed(targets), measure=True)
    with router:
        numbers = [-2, -1, 0, 1, 2]
        for n in range(1, 6):
            for sample in product(numbers, repeat=n):
                xs = list(sample)
                expected = max(
                    sum(xs[i:j]) for i in range(n) for j in range(i + 1, n + 1)
                )
                out = mod.max_subarray(array=xs)
                assert type(out) is int and out == expected == original(xs)
                assert mod.span(xs) == max(xs) - min(xs)
                assert mod.total(xs) == sum(xs)
                assert mod.chained(xs) == sum(xs[1:]) - xs[0]
                assert tuple(xs) == sample
        for bound in (-(2**31), 2**31 - 1):
            xs = [bound] * 65536
            assert mod.max_subarray(xs) == original(xs)
            assert mod.total(xs) == sum(xs)
        calls = router.counts["crossings"]
        for bad in ([], [0] * 65537, [False], [2**31], [-(2**31) - 1], [0.5], (1, 2)):
            with pytest.raises(DomainError):
                mod.max_subarray(bad)
        assert router.counts["crossings"] == calls
        assert router.counts["copied_bytes"] > 2 * 65536 * 4
    assert mod.max_subarray is original
    sys.modules.pop(path.stem)


@native
def test_fresh_workers_with_integer_contract(tmp_path):
    m, files, _ = application(EXAMPLE / "application.json")
    rows = cases(EXAMPLE / "challenge.json")
    folder = tmp_path / "build"
    targets, errors = emit(folder, m, files)
    assert targets and not errors
    compile_source(folder)
    survey = collect(m, files, rows)
    plan = packed(targets)
    result = run(m, files, rows, "profile", plan=plan, candidate=str(folder))
    assert difference(survey["observations"], result["observations"]) is None
    route_check(targets, survey["graph"], plan, result)
    assert result["abi"]["subject:max_subarray"] == len(rows)


@native
def test_integer_witness_stays_in_domain(tmp_path):
    m, files, _ = application(EXAMPLE / "application.json")
    folder = tmp_path / "build"
    targets, _ = emit(folder, m, files)
    path = folder / "port.rs"
    path.write_text(path.read_text().replace("i64::max", "i64::min"))
    compile_source(folder)
    rows = [dict(id="first", args=[[0]]), dict(id="bad", args=[[4, 8, -7, 11]])]
    survey = collect(m, files, rows)
    result = Challenge(m, files, rows, survey, folder, targets).test(packed(targets))
    assert result["status"] == "incompatible"
    witness = result["witness"]
    assert witness["reproduced"] and len(witness["cases"]) == 1
    reduced = witness["cases"][0]["args"][0]
    assert 0 < len(reduced) < 4 and all(type(n) is int for n in reduced)


@pytest.mark.parametrize(
    "bad",
    [
        "for x in xs: a = a + a",
        "for x in xs: a = a + 9223372036854775807",
        "for i in range(len(xs)): a = xs[i+1]",
        "for x in xs: a += xs[-2]",
        "for x in xs: a = x * 2",
        "for x in xs: a = int(x)",
        "for x in xs: a = xs[False]",
        "for x in xs: a = 0.25",
        "for x in xs: a += True",
        "for x in xs: x = 12",
        "for x in xs: max = 1",
        "for a in xs: a += 1",
        "for x in xs: xs = 3",
        "for x in xs: a += b",
        "for i in range(len(xs)): a = i",
        "for x in xs: a = min(1,2,3)",
        "for x in xs: a = xs.pop()",
        "for x in xs: a += 1\n else: a += 1",
    ],
)
def test_rejects_unsafe_or_out_of_scope_operations(bad):
    source = f"def f(xs):\n a = 0\n {bad}\n return a\n"
    _, targets, declined = generate(
        {"regions": {"m:f": "int-reduce"}}, {"m.py": source.encode()}
    )
    assert not targets and "m:f" in declined


def test_no_implicit_integer_domain():
    src = b"def f(xs: list[int]): return sum(xs)"
    _, targets, declined = generate({}, {"m.py": src})
    assert not targets and "explicit" in declined["m:f"]
    assert arguments({"args": [{"$i32": [1, -1], "repeat": 2}]})[0] == [[1, -1, 1, -1]]
    for value in (
        {"$i32": [True]},
        {"$i32": []},
        {"$i32": [-(2**31) - 1]},
        {"$i32": [1], "repeat": 65537},
    ):
        with pytest.raises(ValueError):
            arguments({"args": [value]})
