"""Use an existing trusted PyPNG package on the already-published images.

This is a consumer test. It never selects a plan, issues a release or times calls.
Run in a fresh process with python -I. No MorphProof installation is needed.
"""

from __future__ import annotations

import argparse
import ctypes
from hashlib import sha256
import importlib
import json
from pathlib import Path
import platform
import subprocess
import sys


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def replay(root, data):
    root = root.resolve()
    experiments = Path(__file__).resolve().parent
    archive = experiments / "results-v2/github-scientific.json"
    rows = json.loads(archive.read_bytes())["checks"]["photographic"]["notices"]
    tables = {key: value for item in rows for key, value in item.items()}
    sources = tables["sources"]["files"]
    expected_pixels = tables["finish"]["delivery"]["live"]["pixel_sha256"]
    images = []
    for source in sources:
        blob = subprocess.check_output(
            ["git", "-C", str(data), "cat-file", "blob", source["blob"]]
        )
        require(sha256(blob).hexdigest() == source["sha256"], "Unexpected image")
        images.append(blob)
    require(len(images) == len(expected_pixels) == 4, "Missing image")
    release = root / "mp_release"
    manifest = json.loads((release / "release.json").read_bytes())
    for name in ("decode.py", "png.py"):
        require(
            (root / name).read_bytes()
            == (experiments.parent / "examples/png" / name).read_bytes(),
            "Use the packaged example source",
        )
    plan = manifest["plan"]
    members = plan["members"]
    require(
        members and set(members) <= tables["reference"]["calls"].keys(),
        "Expected PNG filters",
    )
    sys.path.insert(0, str(root))
    png = importlib.import_module("png")
    decode = importlib.import_module("decode")
    package = importlib.import_module("mp_release")
    require(
        Path(png.__file__).resolve().parent
        == Path(decode.__file__).resolve().parent
        == root
        and Path(package.__file__).resolve().parent == release,
        "Wrong package",
    )
    entry = decode.read
    functions = {k.split(":")[1]: getattr(png, k.split(":")[1]) for k in members}
    baseline = [entry(image) for image in images]
    require(
        [sha256(r[-1]).hexdigest() for r in baseline] == expected_pixels,
        "Original pixels differ",
    )

    router = package.enable()
    records = []
    try:
        require(package.enable() is router, "Activation was not idempotent")
        # Resolve the compiled exports independently of the Python wrapper counters.
        metadata = json.loads((release / "regions.json").read_bytes())["targets"]
        library = ctypes.PyDLL(
            str(release / json.loads((release / "build.json").read_bytes())["library"])
        )
        counters = {}
        for key, target in metadata.items():
            fn = getattr(library, target["symbol"] + "_count")
            fn.argtypes = []
            fn.restype = ctypes.c_uint64
            counters[key] = fn
        expected = dict.fromkeys(counters, 0)
        require(
            members
            and set(members) <= counters.keys()
            and all(fn() == 0 for fn in counters.values()),
            "Need fresh native counters",
        )
        for leg, active in enumerate((True, False, True)):
            if leg == 1:
                router.rollback()
            elif leg == 2:
                router.enable()
            require(router.active == active and decode.read is entry, "Entry changed")
            require(
                all((getattr(png, k) is f) != active for k, f in functions.items()),
                "Wrong filter identity",
            )
            for s, image, want in zip(sources, images, baseline, strict=True):
                actual = entry(image)
                require(
                    type(actual) is tuple
                    and tuple(map(type, actual)) == tuple(map(type, want))
                    and actual == want,
                    "Different API output",
                )
                if active:
                    for k in members:
                        expected[k] += s["filters"].get(
                            k.removeprefix("png:undo_filter_"), 0
                        )
                compiled = {k: fn() for k, fn in counters.items()}
                require(compiled == expected, "Unexpected Rust calls")
                require(
                    router.counts["crossings"] == sum(compiled.values())
                    and not router.counts["native_failures"],
                    "Wrong wrapper counters",
                )
                records.append(
                    dict(
                        image=s["name"],
                        active=active,
                        pixel_sha256=sha256(actual[-1]).hexdigest(),
                        abi=compiled,
                        crossings=router.counts["crossings"],
                    )
                )
    finally:
        router.rollback()
    router.rollback()
    require(
        not router.active and all(getattr(png, k) is f for k, f in functions.items()),
        "Final rollback failed",
    )
    require("morphproof" not in sys.modules, "Imported the development engine")
    return dict(
        system=platform.system(),
        machine=platform.machine(),
        python=platform.python_version(),
        plan=plan,
        port_sha256=sha256((release / "port.rs").read_bytes()).hexdigest(),
        original_restored=True,
        observations=records,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("package", type=Path)
    p.add_argument("checkout", type=Path)
    args = p.parse_args()
    print(json.dumps(replay(args.package, args.checkout), indent=2))
