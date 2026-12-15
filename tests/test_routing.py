"""Aggregate counters can conceal both a skipped request and a repeated call."""

from __future__ import annotations

import copy
import pytest

from morphproof.app.routing import check_requests, check_transfer


KEY = "entry:normalize"
TARGETS = {KEY: {"kind": "map", "chunkable": True}}
PLAN = {"members": [KEY], "batch": 32}


def graph(sizes):
    return {
        "by_request": [
            {KEY: {"calls": 1, "batch_32": max(1, (n + 31) // 32)}}
            if n is not None
            else {}
            for n in sizes
        ]
    }


def result(counts, python=None):
    data = dict(
        native_by_call=[{KEY: n} if n else {} for n in counts],
        abi={KEY: counts[-1]},
        observations=[{} for n in counts],
        transitions=[dict(action=s) for s in ["rollback", "enable", "rollback"]],
    )
    if python is not None:
        data["graph"] = graph(python)
    return data


def test_independent_expected_crossings_per_request():
    original = graph([0, 33, None, 32, 64])
    check_requests(TARGETS, original, PLAN, result([1, 3, 3, 4, 6]))
    for counts in ([0, 3, 3, 4, 6], [1, 3, 4, 4, 6], [1, 2, 2, 5, 6]):
        with pytest.raises(ValueError, match="crossed the ABI"):
            check_requests(TARGETS, original, PLAN, result(counts))
    with pytest.raises(ValueError, match="Missing per-request"):
        check_requests(TARGETS, original, PLAN, result([1, 3, 3, 6]))


def test_rollback_requires_real_original_calls_and_no_skipped_or_repeated_work():
    original = {"graph": graph([0, 33] * 3)}
    correct = result([1, 3, 3, 3, 4, 6], [None, None, 0, 33, None, None])
    check_transfer(TARGETS, PLAN, original, correct, 2)
    hidden = copy.deepcopy(correct)
    hidden["graph"]["by_request"][2] = {}
    with pytest.raises(ValueError, match="unexpected Python execution"):
        check_transfer(TARGETS, PLAN, original, hidden, 2)
    extra = copy.deepcopy(correct)
    extra["native_by_call"][4] = {KEY: 5}
    with pytest.raises(ValueError, match="crossed the ABI"):
        check_transfer(TARGETS, PLAN, original, extra, 2)
    with pytest.raises(ValueError, match="Missing per-request"):
        check_transfer(TARGETS, PLAN, original, result([1, 3, 3, 3, 4, 6]), 2)
