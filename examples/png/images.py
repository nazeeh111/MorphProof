"""Generate deterministic RGB PNG files. All bytes occur before the timed call."""

import base64
import json
import struct
import zlib


def chunk(kind, body):
    return (
        struct.pack(">I", len(body))
        + kind
        + body
        + struct.pack(">I", zlib.crc32(kind + body))
    )


def image(width, height, filters, seed):
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    filtered = bytes((i * 17 + seed) % 256 for i in range(width * 3))
    rows = b"".join(
        bytes([filters[i % len(filters)]]) + filtered for i in range(height)
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def case(width, height, filters, seed):
    blob = image(width, height, filters, seed)
    return {
        "id": f"rgb-{width}x{height}-{seed}",
        "args": [{"$bytes": base64.b64encode(blob).decode("ascii")}],
    }


if __name__ == "__main__":
    print(
        json.dumps(
            [case(7, 8, [4, 2, 1, 3], 1), case(384, 160, [1, 2, 3, 4], 17)], indent=2
        )
    )
