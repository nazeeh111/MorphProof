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
