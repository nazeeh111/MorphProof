"""Post-evaluation check of PNG scanline types without using the application.

Run against the original working directory of image_holdout.py. This
diagnostic defaults to noninterlaced eight-bit indexed PNGs. The separate
scientific benchmark also accepts gray and truecolor files. Never use the
counts to select or replace inputs.
"""

import argparse
import base64
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import zlib


def histogram(png, *, photographic=False):
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG signature")
    w, h, bits, kind, compression, filtering, interlace = struct.unpack(
        ">IIBBBBB", png[16:29]
    )
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4} if photographic else {3: 1}
    if kind not in channels or (bits, compression, filtering, interlace) != (
        8,
        0,
        0,
        0,
    ):
        raise ValueError("Unexpected PNG sample type or scanline layout")
    stride = w * channels[kind] + 1
    offset = 8
    payload = bytearray()
    while offset < len(png):
        size, tag = struct.unpack(">I4s", png[offset : offset + 8])
        chunk = png[offset + 8 : offset + 8 + size]
        crc = struct.unpack(">I", png[offset + 8 + size : offset + 12 + size])[0]
        if zlib.crc32(tag + chunk) != crc:
            raise ValueError("Chunk checksum differs")
        if tag == b"IDAT":
            payload.extend(chunk)
        offset += 12 + size
    raw = zlib.decompress(payload)
    if len(raw) != h * stride:
        raise ValueError("Unexpected scanline length")
    counts = Counter(raw[::stride])
    if any(f > 4 for f in counts):
        raise ValueError("Invalid PNG filter")
    return counts


def inspect(root):
    report = {}
    for group in ("72", "618"):
        folder = root / group
        sources = json.loads((folder / "result.json").read_bytes())["sources"]
        workload = json.loads((folder / "workload.json").read_bytes())
        total = Counter()
        rows = {}
        for source, row in zip(sources, workload, strict=True):
            data = base64.b64decode(row["args"][0]["$bytes"], validate=True)
            if sha256(data).hexdigest() != source["sha256"]:
                raise ValueError("Payload digest changed")
            counts = histogram(data)
            rows[source["path"]] = counts
            total.update(counts)
        report[group] = dict(by_file=rows, totals=total)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    print(json.dumps(inspect(p.parse_args().directory), indent=2))
