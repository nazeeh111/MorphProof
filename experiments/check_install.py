"""Run in an isolated consumer interpreter against a trusted exported overlay.

python -I experiments/check_install.py runs/delivery
"""

from __future__ import annotations

import base64
import hashlib
import importlib
import json
from pathlib import Path
import sys


def require(value, message):
    if not value:
        raise RuntimeError(message)


def png_app(root, release):
    import decode
    import png

    cases = json.loads((root / "mp_release/workload.json").read_bytes())
    images = [
        base64.b64decode(row["args"][0]["$bytes"], validate=True) for row in cases
    ]
    functions = {
        key: getattr(png, key.split(":")[1]) for key in release["plan"]["members"]
    }
    original = [decode.read(image) for image in images]
    yield dict(
        images=len(original),
        pixel_sha256=[hashlib.sha256(data[-1]).hexdigest() for data in original],
    )
    for phase in ("native", "original", "native"):
        for i, image in enumerate(images):
            require(decode.read(image) == original[i], f"{phase} output changed")
        for key, function in functions.items():
            now = getattr(png, key.split(":")[1])
            require((now is function) == (phase == "original"), "Wrong PNG binding")
        yield None


def meter_app(root, release):
    import meter

    # Compute one untouched sequence, then start a distinct live channel
    # before attaching. Keep an alias across all switches.
    xs = [[0.125, -0.25], [0.5, -0.125] * 100, [-0.625, 0.125], [1.5, -0.25] * 123]
    original = meter.submit
    results = [meter.submit("oracle", row) for row in xs]
    expected = [(row["level"], row["peak"]) for row in results]
    actual = meter.submit("live", xs[0])
    require(
        (actual["level"], actual["peak"]) == expected[0], "Initial observation differs"
    )
    instance = meter.meters["live"]
    yield dict(calls=3)
    for i, row in enumerate(xs[1:], 1):
        response = meter.submit(channel="live", samples=row)
        require(
            (response["level"], response["peak"]) == expected[i], "Live state differs"
        )
        require(
            (instance.level, instance.peak) == expected[i], "Existing alias differs"
        )
        require(meter.meters["live"] is instance, "Replaced the application object")
        if i == 2:
            require(meter.submit is original, "Original callable was not restored")
        yield None


def main(root):
    root = root.resolve()
    sys.path.insert(0, str(root))
    release = json.loads((root / "mp_release/release.json").read_bytes())
    entry = json.loads((root / "application.json").read_bytes())["entry"]
    consumer = {"decode:read": png_app, "meter:submit": meter_app}[entry](root, release)
    report = next(consumer)
    package = importlib.import_module("mp_release")
    router = package.enable()
    require(package.enable() is router, "Duplicate activation")
    counts = []
    for i, action in enumerate((router.rollback, router.enable, router.rollback)):
        next(consumer)
        counts.append(router.counts["crossings"])
        action()
        require(router.active == (i == 1), "Unexpected router state")
    require(
        0 < counts[0] == counts[1] < counts[2], "Native counts differ across switches"
    )
    require(not router.counts["native_failures"], "Native call failed")
    router.rollback()
    require(not router.active, "Rollback must be idempotent")
    require("morphproof" not in sys.modules, "Consumer imported development engine")
    print(
        json.dumps(
            dict(
                entry=entry,
                status="compatible",
                crossings=counts,
                rollback="compatible",
                **report,
            )
        )
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
