"""Native PNG comparison via Pillow on these RGB fixtures."""

from io import BytesIO

from PIL import Image, PngImagePlugin  # noqa: F401


def read(image):
    with Image.open(BytesIO(image), formats=["PNG"]) as im:
        return im.width, im.height, len(im.getbands()), im.tobytes()
