"""Synthetic specimens only. No corpus access during harness development."""

import base64
from hashlib import sha1
from pathlib import Path
import runpy
import struct
import zlib

import pytest

BASE = Path(__file__).resolve().parents[1]


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.syspath_prepend(str(BASE / "experiments"))
    return runpy.run_path(str(BASE / "experiments/scientific_png.py"))


@pytest.mark.parametrize(("color", "planes"), [(0, 1), (2, 3), (3, 1), (4, 2), (6, 4)])
def test_stride_and_filter_counts(harness, color, planes):
    chunk = runpy.run_path(str(BASE / "examples/png/images.py"))["chunk"]
    header = struct.pack(">IIBBBBB", 17, 7, 8, color, 0, 0, 0)
    pixels = bytes([4, 3, 1, 0, 2, 0, 0]) * (17 * planes // 7 + 1)
    scanlines = b"".join(
        bytes([k]) + pixels[: 17 * planes] for k in (4, 0, 0, 2, 3, 1, 4)
    )
    body = zlib.compress(scanlines)
    image = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + (chunk(b"PLTE", bytes(range(256)) * 3) if color == 3 else b"")
        + chunk(b"IDAT", body[:7])
        + chunk(b"IDAT", body[7:])
        + chunk(b"IEND", b"")
    )
    oid = sha1(b"blob " + str(len(image)).encode() + b"\0" + image).hexdigest()
    item, call = harness["material"]("fixture", image, oid)
    assert item["filters"] == dict(none=2, sub=1, up=1, average=1, paeth=2)
    assert base64.b64decode(call["args"][0]["$bytes"]) == image
    with pytest.raises(ValueError, match="identity"):
        harness["material"]("fixture", image, "0" * 40)
    with pytest.raises(ValueError, match="checksum"):
        harness["histogram"](image[:-1] + bytes([image[-1] ^ 1]), photographic=True)
    if color != 3:
        with pytest.raises(ValueError, match="layout"):
            harness["histogram"](image)


def test_truncated_annotation_is_never_silently_accepted(harness, tmp_path):
    with pytest.raises(ValueError, match="too long"):
        harness["publish"](tmp_path, "synthetic", {"x": "z" * 3990})
    assert (tmp_path / "synthetic.json").is_file()


def test_swapped_work_cannot_pass_with_correct_total(harness):
    check = harness["check_filters"]
    plan = {"members": ["png:undo_filter_up", "png:undo_filter_sub"]}
    inputs = [dict(filters=dict(up=1, sub=3)), dict(filters=dict(up=2, sub=1))]
    trace = dict(logical=[[1, 3], [2, 1]] * 3, native=[[1, 3], [3, 4]])
    totals = dict(zip(plan["members"], [3, 4]))
    check(inputs, plan, trace, totals)
    trace["native"][0] = [2, 1]
    with pytest.raises(ValueError, match="crossings"):
        check(inputs, plan, trace, totals)
    with pytest.raises(ValueError, match="census"):
        check(inputs[::-1], plan, trace, totals)
