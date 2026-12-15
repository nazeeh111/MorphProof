"""Draft a local application snapshot from an import root without importing the project."""

from __future__ import annotations

import ast
from collections import deque
from importlib.util import resolve_name
import json
from pathlib import Path
import re
import sys

from .app.spec import application, digest, save, source_file
from .app.lower import generate


def parts(module):
    tokens = module.split(".")
    if not all(name.isascii() and name.isidentifier() for name in tokens):
        raise ValueError(f"Expected an importable module name, got {module!r}")
    return tokens


def locate(root, module):
    path = root
    for token in parts(module):
        path = path / token
        if path.is_symlink():
            raise ValueError(f"Local module path includes a symlink: {module}")
    matches = []
    for file in (path.with_suffix(".py"), path / "__init__.py"):
        if file.is_symlink():
            raise ValueError(f"Local module path includes a symlink: {module}")
        if file.is_file():
            matches.append(file.relative_to(root).as_posix())
    if len(matches) > 1:
        raise ValueError(f"Both module and package exist for {module}")
    return matches[0] if matches else None


def scan(root, entry, include):
    """Follow ordinary imports conservatively, including unreachable and optional ones."""
    module, separator, function = entry.partition(":")
    if not separator or not function.isidentifier() or not function.isascii():
        raise ValueError("Expected a synchronous module:function entry")
    pending = deque([module, *include])
    seen, sources, external, unresolved = set(), {}, set(), []
    entry_found = False

    def imported(name, node):
        if locate(root, name):
            pending.append(name)
        elif name.split(".")[0] not in sys.stdlib_module_names:
            external.add(name)
            if isinstance(node, ast.ImportFrom) and node.level:
                unresolved.append(
                    dict(
                        source=filename,
                        line=node.lineno,
                        kind="missing relative import",
                        module=name,
                    )
                )

    while pending:
        name = pending.popleft()
        if name in seen:
            continue
        if len(seen) >= 256:
            raise ValueError(
                "More than 256 modules. Narrow the import root or use a reviewed source manifest."
            )
        filename = locate(root, name)
        if filename is None:
            raise ValueError(f"Missing local module {name}")
        seen.add(name)
        tokens = parts(name)
        for end in range(1, len(tokens)):
            parent = ".".join(tokens[:end])
            if not (locate(root, parent) or "").endswith("/__init__.py"):
                raise ValueError(f"Missing package initializer for {parent}")
            pending.append(parent)
        data = source_file(root, filename).read_bytes()
        sources[filename] = data
        tree = ast.parse(data, filename=filename)
        if name == module:
            entry_found = (
                sum(
                    isinstance(n, ast.FunctionDef) and n.name == function
                    for n in tree.body
                )
                == 1
            )
        package = name if filename.endswith("/__init__.py") else name.rpartition(".")[0]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for item in node.names:
                    imported(item.name, node)
            elif isinstance(node, ast.ImportFrom):
                try:
                    target = resolve_name(
                        "." * node.level + (node.module or ""), package
                    )
                except ImportError as exc:
                    raise ValueError(
                        f"Cannot resolve {filename} line {node.lineno}"
                    ) from exc
                imported(target, node)
                for item in node.names:
                    if item.name == "*":
                        unresolved.append(
                            dict(
                                source=filename,
                                line=node.lineno,
                                kind="wildcard import",
                                module=target,
                            )
                        )
                    elif (locate(root, target) or "").endswith("/__init__.py"):
                        child = target + "." + item.name
                        if locate(root, child):
                            pending.append(child)
            elif isinstance(node, ast.Call) and (
                isinstance(node.func, ast.Name)
                and node.func.id in ("__import__", "import_module")
                or isinstance(node.func, ast.Attribute)
                and node.func.attr == "import_module"
            ):
                unresolved.append(
                    dict(
                        source=filename,
                        line=node.lineno,
                        kind="possible dynamic import",
                    )
                )
    if not entry_found:
        raise ValueError("Define one synchronous top-level function for this entry")
    return sources, sorted(external), unresolved


def initialize(import_root, entry, output, *, include=(), notices=(), effects="pure"):
    """Copy the discovered source closure into a new editable project. Do not run the application."""
    root, dest = Path(import_root).resolve(), Path(output).absolute()
    if not root.is_dir() or effects not in ("pure", "local"):
        raise ValueError("Use an import root and pure or local effects")
    if dest.exists() or dest.is_symlink():
        raise ValueError("Use a new directory for the application snapshot")
    files, external, unresolved = scan(root, entry, include)
    m = dict(
        schema="morphproof/application@1",
        entry=entry,
        sources=sorted(files),
        effects=effects,
    )
    for name in notices:
        if (
            not re.fullmatch(r"(?:LICENSE|NOTICE)[A-Za-z0-9._-]*", name)
            or name in files
        ):
            raise ValueError(
                "Use distinct license or notice files from the import root"
            )
        file = root / name
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 2**22:
            raise ValueError(f"Invalid notice {name}")
        files[name] = file.read_bytes()
    if notices:
        m["notices"] = list(notices)
    # These are only syntax hints. Execution still requires reviewed input,
    # numerical, aliasing, dependency and effect contracts.
    _, targets, declined = generate(m, files)
    hints = {key: meta["kind"] for key, meta in targets.items()}
    result = dict(
        schema="morphproof/draft@1",
        entry=entry,
        files={name: digest(files[name]) for name in sorted(files)},
        external_imports=external,
        review=unresolved,
        syntax_hints=hints,
        declined=declined,
        executed=False,
    )
    for name, data in files.items():
        if (root / name).read_bytes() != data:
            raise ValueError("Repository changed while drafting")
    dest.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        dst = dest / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("xb") as stream:
            stream.write(data)
    save(dest / "application.json", m)
    if application(dest / "application.json")[1] != files:
        raise ValueError("Staged project does not match the source")
    save(dest / "inventory.json", result)
    return result


def configure(commands):
    cmd = commands.add_parser(
        "init",
        help="Draft a source manifest from a Python import root without importing it",
    )
    cmd.add_argument("root", type=Path)
    cmd.add_argument("--entry", required=True, help="Public module:function")
    cmd.add_argument(
        "--include",
        action="append",
        default=[],
        help="Additional local module, repeatable",
    )
    cmd.add_argument(
        "--notice",
        action="append",
        default=[],
        help="License or notice filename, repeatable",
    )
    cmd.add_argument("--effects", choices=("pure", "local"), default="pure")
    cmd.add_argument("-o", "--output", type=Path, required=True)

    def execute(args):
        report = initialize(
            args.root,
            args.entry,
            args.output,
            include=args.include,
            notices=args.notice,
            effects=args.effects,
        )
        print(
            json.dumps(
                dict(
                    application=str(args.output / "application.json"),
                    inventory=str(args.output / "inventory.json"),
                    sources=len(report["files"]) - len(args.notice),
                    external_imports=report["external_imports"],
                    review=report["review"],
                    syntax_hints=report["syntax_hints"],
                    next="Review sources, dependencies, effects and supported domains before running trusted workloads.",
                ),
                indent=2,
            )
        )
        return 0

    cmd.set_defaults(execute=execute)
