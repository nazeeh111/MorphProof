from pathlib import Path

import pytest

from morphproof.app.spec import application, cases
from morphproof.app.survey import run
from morphproof.project import initialize


def test_follows_relative_imports_and_cycles_without_execution(tmp_path):
    root = tmp_path / "src"
    p = root / "pkg"
    p.mkdir(parents=True)
    (p / "__init__.py").write_text("from . import model\n")
    (p / "model.py").write_text(
        "from .helpers import score\nfrom . import optional\nimport numpy as np\nraise RuntimeError('must never run')\ndef predict(xs): return score(xs)\n"
    )
    (p / "helpers.py").write_text(
        "from . import model\ndef score(xs): return sum(xs)\n"
    )
    (p / "optional.py").write_text(
        "from importlib import import_module\nengine=import_module('pkg.plugin')\n"
    )
    (p / "plugin.py").write_text("class Plugin: pass\n")
    (root / "unrelated.py").write_text("raise RuntimeError()\n")
    (root / "LICENSE").write_text("test notice\n")
    out = tmp_path / "snapshot"
    result = initialize(
        root, "pkg.model:predict", out, include=["pkg.plugin"], notices=["LICENSE"]
    )
    manifest, files, _ = application(out / "application.json")
    assert manifest["notices"] == ["LICENSE"]
    assert sorted(files) == [
        "LICENSE",
        "pkg/__init__.py",
        "pkg/helpers.py",
        "pkg/model.py",
        "pkg/optional.py",
        "pkg/plugin.py",
    ]
    assert result["external_imports"] == ["numpy"]
    assert result["review"] == [
        dict(source="pkg/optional.py", line=2, kind="possible dynamic import")
    ]
    assert (
        not result["executed"]
        and result["syntax_hints"]["pkg.helpers:score"] == "reduce"
    )
    with pytest.raises(ValueError, match="new directory"):
        initialize(root, "pkg.model:predict", out)


def test_png_snapshot_is_runnable(tmp_path):
    root = Path(__file__).resolve().parents[1] / "examples/png"
    dest = tmp_path / "png"
    info = initialize(root, "decode:read", dest)
    manifest, files, _ = application(dest / "application.json")
    assert sorted(files) == ["decode.py", "png.py"]
    assert all(
        info["syntax_hints"][key] == "byte-loop"
        for key in application(root / "application.json")[0]["regions"]
    )
    rows = cases(root / "probe.json")
    a, b, _ = application(root / "application.json")
    assert run(manifest, files, rows)["observations"] == run(a, b, rows)["observations"]


def test_no_ambiguous_or_linked_sources(tmp_path):
    p = tmp_path / "local.py"
    p.write_text("def f(xs): return xs\n")
    with pytest.raises(ValueError, match="module"):
        initialize(tmp_path, "../local:f", tmp_path / "out")
    (tmp_path / "local").mkdir()
    (tmp_path / "local/__init__.py").write_text("")
    with pytest.raises(ValueError, match="Both module"):
        initialize(tmp_path, "local:f", tmp_path / "out")
    (tmp_path / "link.py").symlink_to(p)
    with pytest.raises(ValueError, match="symlink"):
        initialize(tmp_path, "link:f", tmp_path / "out")
