"""Post-run cross-check of four pinned image hashes with the standard library.

Implement just the 8-bit, noninterlaced gray and RGB layouts in this study.
The predictor rules are in https://www.w3.org/TR/png-3/#9Filters .
No application module, Rust binding or external decoder is imported.
"""

from __future__ import annotations

import argparse
import base64
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import zlib

REVISION = "a160f384523ac70173d069954b7084bee79fb68e"
NAMES = ("astronaut", "camera", "coffee", "coins")
TABLE = Path(__file__).resolve().parent / "results-v2/github-scientific.json"


def decode(png):
    if not png.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        raise ValueError("Incorrect signature")
    width, height, bits, color, compression, filtering, interlace = struct.unpack_from(
        ">IIBBBBB", png, 16
    )
    if color not in (0, 2) or (bits, compression, filtering, interlace) != (8, 0, 0, 0):
        raise ValueError("Expected straight eight-bit gray or RGB")
    data = bytearray()
    pos = 8
    while pos < len(png):
        size, tag = struct.unpack_from(">I4s", png, pos)
        end = pos + 8 + size
        if zlib.crc32(png[pos + 4 : end]) != struct.unpack_from(">I", png, end)[0]:
            raise ValueError("CRC mismatch")
        if tag == b"IDAT":
            data.extend(png[pos + 8 : end])
        pos = end + 4
    planes = 1 if color == 0 else 3
    stride = width * planes
    encoded = zlib.decompress(data)
    if tag != b"IEND" or len(encoded) != height * (stride + 1):
        raise ValueError("Incomplete file")
    pixels = sha256()
    counts = Counter()
    # Zero padding to the left lets each component look back exactly one pixel.
    above = bytearray(planes + stride)
    for offset in range(0, len(encoded), stride + 1):
        flag = encoded[offset]
        if flag > 4:
            raise ValueError("Unknown row filter")
        counts[("none", "sub", "up", "average", "paeth")[flag]] += 1
        row = bytearray(planes + stride)
        for i, delta in enumerate(encoded[offset + 1 : offset + 1 + stride], planes):
            left, top, corner = row[i - planes], above[i], above[i - planes]
            if flag == 4:
                forecast = left + top - corner
                # Stable minimum preserves the specified tie order.
                predictor = min((left, top, corner), key=lambda v: abs(v - forecast))
            else:
                predictor = (0, left, top, (left + top) // 2)[flag]
            row[i] = (predictor + delta) % 256
        pixels.update(row[planes:])
        above = row
    return width, height, planes, counts, pixels.hexdigest()


def check_corpus(repo):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    if git("rev-parse", "HEAD").decode().strip() != REVISION:
        raise ValueError("Incorrect data revision")
    notes = json.loads(TABLE.read_bytes())["checks"]["photographic"]["notices"]
    tables = {k: v for item in notes for k, v in item.items()}
    sources = tables["sources"]["files"]
    observed = tables["reference"]["observations"]
    delivered = tables["finish"]["delivery"]["live"]["pixel_sha256"]
    calls, verified = [], []
    for name, source, obs, reported in zip(
        NAMES, sources, observed, delivered, strict=True
    ):
        obj = REVISION + ":skimage/data/" + name + ".png"
        oid = git("rev-parse", obj).decode().strip()
        image = git("cat-file", "blob", obj)
        if (name, oid, len(image), sha256(image).hexdigest()) != (
            source["name"],
            source["blob"],
            source["size_bytes"],
            source["sha256"],
        ):
            raise ValueError("Edited source " + name)
        w, h, n, filters, pixels = decode(image)
        result = [["int", i] for i in (w, h, n)] + [["bytes", w * h * n, pixels]]
        if (
            obs["id"] != name
            or obs["after"][2][2][2] != result
            or reported != pixels
            or filters != source["filters"]
        ):
            raise ValueError("Changed pixels or filters " + name)
        calls.append(dict(id=name, args=[{"$bytes": base64.b64encode(image).decode()}]))
        verified.append(
            dict(name=name, decoded_bytes=w * h * n, rows=h, pixel_sha256=pixels)
        )
    workload = sha256(json.dumps(calls, separators=(",", ":")).encode()).hexdigest()
    if workload != tables["sources"]["workload_sha256"]:
        raise ValueError("Reconstructed workload changed")
    return dict(workload_sha256=workload, images=verified)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("checkout", type=Path)
    print(json.dumps(check_corpus(p.parse_args().checkout), indent=2))
