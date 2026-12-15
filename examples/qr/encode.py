"""End-to-end QR encoding, including data selection, error correction and mask search."""

import qrcode


def encode(text):
    qr = qrcode.QRCode(error_correction=qrcode.ERROR_CORRECT_M)
    qr.add_data(text)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    return {
        "version": qr.version,
        "width": len(matrix),
        "rows": [bytes(row) for row in matrix],
    }
