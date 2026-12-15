"""Post-evaluation check of PNG scanline types without using the application.

Run against the original working directory of image_holdout.py. This
diagnostic is intentionally limited to the observed noninterlaced,
eight-bit indexed PNGs. Do not use it to select or replace files.
"""

import argparse
import base64
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import zlib


def histogram(png):
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG signature")
    w, h, bits, kind, compression, filtering, interlace = struct.unpack(
        ">IIBBBBB", png[16:29]
    )
    if (bits, kind, compression, filtering, interlace) != (8, 3, 0, 0, 0):
        raise ValueError("This diagnostic expects straight, eight-bit palette data")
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
    if len(raw) != h * (w + 1):
        raise ValueError("Unexpected scanline length")
    return Counter(raw[:: w + 1])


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
