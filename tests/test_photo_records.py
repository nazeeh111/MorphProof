"""Independently test the post-experiment decoder and published record checks."""

from hashlib import sha256
from pathlib import Path
import runpy
import struct
import zlib

import pytest

BASE = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(BASE / "experiments/check_results.py"))
DECODE = runpy.run_path(str(BASE / "experiments/verify_pixels.py"))["decode"]


def test_byte_wrap_average_and_first_paeth_tie():
    chunk = runpy.run_path(str(BASE / "examples/png/images.py"))["chunk"]
    header = struct.pack(">IIBBBBB", 3, 6, 8, 0, 0, 0, 0)
    raw = bytes(
        [
            1,
            250,
            9,
            250,
            2,
            0,
            255,
            3,
            3,
            255,
            200,
            253,
            4,
            1,
            2,
            255,
            0,
            7,
            8,
            7,
            4,
            254,
            0,
            0,
        ]
    )
    body = zlib.compress(raw)
    image = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", body[:2])
        + chunk(b"IDAT", body[2:])
        + chunk(b"IEND", b"")
    )
    expected = bytes([250, 3, 253, 250, 2, 0, 124, 7, 0, 125, 9, 255, 7, 8, 7, 5, 5, 5])
    assert DECODE(image) == (
        3,
        6,
        1,
        dict(none=1, sub=1, up=1, average=1, paeth=2),
        sha256(expected).hexdigest(),
    )
    with pytest.raises(ValueError, match="CRC"):
        DECODE(image[:-1] + bytes([image[-1] ^ 1]))


def photos():
    raw = CHECK["load"]("github-scientific.json")
    return {
        k: v
        for item in raw["checks"]["photographic"]["notices"]
        for k, v in item.items()
    }


def test_duplicated_switch_or_changed_baseline_invalidates_result():
    verify = CHECK["verify_photos"]
    tables = photos()
    verify(tables)
    tables["finish"]["delivery"]["live"]["crossings"][1] += 1
    with pytest.raises(ValueError, match="Live routing"):
        verify(tables)
    tables = photos()
    tables["direct"]["roles"] = tables["pillow"]["roles"]
    with pytest.raises(ValueError, match="Wrong baseline"):
        verify(tables)


def test_matching_filter_totals_do_not_hide_reordered_requests():
    tables = photos()
    a, b = tables["sources"]["files"][:2]
    # Both images have 512 rows. Swapping the histograms preserves
    # total calls for every function but changes where they occur.
    a["filters"], b["filters"] = b["filters"], a["filters"]
    with pytest.raises(ValueError, match="Per-file coverage"):
        CHECK["verify_photos"](tables)


@pytest.mark.parametrize(
    "path, value, reason",
    [
        (("entry", "routes", "native_failures"), 1, "fallback"),
        (("entry", "routes", "original:png:undo_filter_up"), 1, "fallback"),
        (("entry", "routes", "success:png:undo_filter_up"), 0, "Profile counter"),
        (("entry", "routes", "native:png:undo_filter_up"), 0, "Profile counter"),
        (("entry", "coverage_gaps"), ["png:undo_filter_up"], "incomplete"),
        (("reference", "calls"), {}, "Missing filter"),
        (("routing", "trace", "names"), ["png:undo_filter_up"], "counter labels"),
        (("routing", "still_python", "png:undo_filter_sub"), 1, "Residual Python"),
        (("finish", "delivery", "offline", "cases"), 0, "Offline coverage"),
        (("finish", "delivery", "live", "images"), 0, "Live routing"),
        (("direct", "metrics", "candidate", "median_worker_ns"), 1, "Worker duration"),
        (("entry", "metrics", "candidate", "calls_per_second"), 1, "Throughput"),
        (("selection", "application"), "0" * 64, "freeze"),
        (("selection", "probes"), "0" * 64, "freeze"),
    ],
)
def test_inconsistent_photographic_evidence(path, value, reason):
    tables = photos()
    record = tables
    for key in path[:-1]:
        record = record[key]
    record[path[-1]] = value
    with pytest.raises(ValueError, match=reason):
        CHECK["verify_photos"](tables)


def test_repeated_development_trial_and_changed_selection():
    tables = photos()
    s = tables["selection"]
    s["attempts"][1] = s["attempts"][0]
    s["selected"] = s["attempts"][0]["id"]
    with pytest.raises(ValueError, match="Development plan"):
        CHECK["verify_photos"](tables)


@pytest.mark.parametrize(
    "field,value",
    [
        ("input_sha256", "1" * 64),
        ("effects", {"files": [], "events": [["stdout", "extra"]]}),
        ("state", ["dict", 0, [["changed", 1]]]),
    ],
)
def test_rehashing_cannot_hide_changed_input_or_effect(field, value):
    tables = photos()
    ref = tables["reference"]
    ref["observations"][0][field] = value
    ref["result_sha256"] = CHECK["digest"](ref["observations"])
    with pytest.raises(ValueError, match="input or effects"):
        CHECK["verify_photos"](tables)


def test_negative_call_time_hidden_in_a_positive_total():
    tables = photos()
    row = tables["entry"]["request_ns"]["original"][0]
    row[0], row[1] = -1, row[0] + row[1] + 1
    with pytest.raises(ValueError, match="Invalid request duration"):
        CHECK["verify_photos"](tables)


def test_consumer_rollback_catches_an_extra_compiled_call():
    ledger = CHECK["load"]("consumer/scientific-darwin.json")
    tables = photos()
    check = CHECK["check_consumer_images"]
    check(tables, ledger)
    ledger["observations"][4]["abi"]["png:undo_filter_average"] += 1
    ledger["observations"][4]["crossings"] += 1
    with pytest.raises(ValueError, match="Consumer replay at call 5"):
        check(tables, ledger)
