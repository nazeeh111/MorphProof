"""Decode every scanline, including signature, chunks, CRC, zlib and row conversion."""

import png


def read(image):
    width, height, rows, info = png.Reader(bytes=image).read()
    return width, height, info["planes"], b"".join(bytes(row) for row in rows)
