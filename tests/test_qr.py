import importlib
from pathlib import Path
import random
import shutil
import sys

import pytest

from morphproof.app.bindings import Router
from morphproof.app.build import compile_source
from morphproof.app.lower import emit
from morphproof.app.spec import application, cases
from morphproof.app.survey import run


QR = Path(__file__).resolve().parents[1] / "examples" / "qr"


@pytest.mark.skipif(shutil.which("rustc") is None, reason="needs rustc")
def test_individual_scores_and_mask_choice(tmp_path, monkeypatch):
    m, files, _ = application(QR / "application.json")
    root = tmp_path / "matrix"
    targets, missed = emit(root, m, files)
    assert not missed and len(targets) == 5
    assert len(targets["qrcode.util:lost_point"]["covers"]) == 4
    compile_source(root)
    monkeypatch.syspath_prepend(str(QR))
    util = importlib.import_module("qrcode.util")
    rng = random.Random(997)
    matrices = [
        [[bool(rng.getrandbits(1)) for _ in range(n)] for _ in range(n)]
        for n in [1, 4, 10, 11, 12, 21, 37, 73, 177]
    ]
    for bits in ["00001011101", "10111010000", "00000000000", "11111111111"]:
        matrices.append([[x == "1" for x in bits] for _ in bits])
    original = {k: getattr(util, k.split(":")[1]) for k in targets}
    scores = {
        key: [
            fn(matrix) if key.endswith(":lost_point") else fn(matrix, len(matrix))
            for matrix in matrices
        ]
        for key, fn in original.items()
    }
    joined = {
        "members": ["qrcode.util:lost_point"],
        "state": "none",
        "batch": 0,
        "transfer": "pack",
    }
    split = dict(joined, members=[k for k in targets if k not in joined["members"]])
    for plan in [joined, split]:
        with Router(root, plan):
            for key in plan["members"]:
                fn = getattr(util, key.split(":")[1])
                results = [
                    fn(matrix)
                    if key.endswith(":lost_point")
                    else fn(matrix, len(matrix))
                    for matrix in matrices
                ]
                assert scores[key] == results
    rows = cases(QR / "probe.json")
    baseline = run(m, files, rows)
    result = run(m, files, rows, candidate=str(root), plan=joined)
    assert baseline["observations"] == result["observations"]
    assert result["abi"] == {"qrcode.util:lost_point": 8 * len(rows)}
    for name in list(sys.modules):
        if name == "qrcode" or name.startswith("qrcode."):
            sys.modules.pop(name, None)
