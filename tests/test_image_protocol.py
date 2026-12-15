"""Check the harness on generated fixtures only. No network or external files."""

from __future__ import annotations

import base64
from hashlib import sha1
from pathlib import Path
from runpy import run_path

import pytest


BASE = Path(__file__).resolve().parents[1]


def test_external_sample_rule_and_blob_integrity(monkeypatch):
    monkeypatch.syspath_prepend(str(BASE / "experiments"))
    app = run_path(str(BASE / "experiments/image_holdout.py"))
    generate = run_path(str(BASE / "examples/png/images.py"))
    image = generate["image"](72, 72, [0, 1, 2, 3, 4], 72)
    oid = sha1(b"blob " + str(len(image)).encode() + b"\0" + image).hexdigest()
    frames = [
        dict(type="blob", mode="100644", path=f"{n}.png", sha=oid) for n in range(11)
    ]
    frames.append(dict(type="blob", mode="120000", path="link.png", sha=oid))
    choice = app["choose"](frames, 72)
    assert len(choice) == 6 and choice == app["choose"](list(reversed(frames)), 72)
    assert all(
        "link" not in r["path"] and r["path"].startswith("color/72x72/") for r in choice
    )
    with pytest.raises(ValueError, match="Insufficient"):
        app["choose"](frames[:3], 72)
    body = dict(content=base64.b64encode(image).decode(), encoding="base64")
    monkeypatch.setitem(app["material"].__globals__, "api", lambda path: body)
    output = app["material"](choice[0], 72)
    assert base64.b64decode(output["args"][0]["$bytes"]) == image
    with pytest.raises(ValueError, match="identity"):
        app["material"](dict(choice[0], blob="bad"), 72)
    with pytest.raises(ValueError, match="dimensions"):
        app["material"](choice[0], 618)
