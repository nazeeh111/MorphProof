"""Trusted applications only. A fresh interpreter and disposable cwd for each run."""

from __future__ import annotations

import importlib
import inspect
import io
import os
import sys
import tracemalloc
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from time import perf_counter_ns

from .profile import Graph
from .spec import arguments, canonical, digest, loads, module_path, observed


class Effects:
    """Route relative file writes to the worker cwd. Refuse some common escapes."""

    def __init__(self):
        self.cwd = Path.cwd()
        self.events = []
        self.refused = []

    def __call__(self, event, args):
        if event == "open":
            path, _, flags = args
            if not (
                flags
                & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
            ):
                return
        elif event == "os.mkdir":
            path = args[0]
        elif event.startswith(
            (
                "socket.",
                "subprocess.",
                "os.exec",
                "os.spawn",
                "os.posix_spawn",
                "os.fork",
                "os.system",
                "os.symlink",
                "os.link",
                "os.remove",
                "os.rmdir",
                "os.rename",
                "os.chdir",
                "os.truncate",
                "os.putenv",
                "os.unsetenv",
                "os.chmod",
                "os.chown",
            )
        ):
            path = None
        else:
            return
        if isinstance(path, (str, bytes)):
            absolute = Path(os.fsdecode(path)).resolve()
            if absolute.is_relative_to(self.cwd):
                self.events.append([event, absolute.relative_to(self.cwd).as_posix()])
                return
        self.refused.append(event)
        raise PermissionError(f"Unsupported external effect {event}")

    def state(self):
        if self.refused:
            raise ValueError(f"Refused external effects {self.refused}")
        files = []
        for path in sorted(self.cwd.rglob("*")):
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError("Unsupported local effect")
            files.append(
                [
                    path.relative_to(self.cwd).as_posix(),
                    digest(path.read_bytes()) if path.is_file() else None,
                ]
            )
        result = {"events": self.events, "files": files}
        self.events = []
        return result


class Stream(io.TextIOBase):
    def __init__(self, effects, channel):
        self.effects, self.channel = effects, channel

    def write(self, text):
        if not isinstance(text, str):
            raise TypeError("Expected text")
        if text:
            self.effects.events.append([self.channel, text])
        return len(text)


def load(root, manifest):
    name, attr = manifest["entry"].split(":")
    app = importlib.import_module(name)
    expected = root / module_path(manifest["entry"], dict.fromkeys(manifest["sources"]))
    if Path(app.__file__).resolve() != expected:
        raise ValueError("Entry point did not resolve to the snapshot")
    function = getattr(app, attr)
    if not inspect.isfunction(function) or inspect.iscoroutinefunction(function):
        raise ValueError("Expected a synchronous Python entry point")
    return function


def observe(function, row, effects, pure, profile):
    args, kwargs = arguments(row)
    inspect.signature(function).bind(*args, **kwargs)
    owners = []
    before = digest(canonical(observed((args, kwargs), owners)))
    started = perf_counter_ns()
    with profile:
        try:
            value = function(*args, **kwargs)
        except Exception as exc:
            value = None
            outcome = {
                "raises": {
                    "type": f"{type(exc).__module__}.{type(exc).__qualname__}",
                    "message": str(exc),
                }
            }
        else:
            outcome = {"returns": True}
    elapsed = perf_counter_ns() - started
    local = effects.state()
    if pure and any(local.values()):
        raise ValueError(f"{row['id']} produced undeclared local effects")
    # A single graph relates the result to both sets of caller-owned arguments.
    return dict(
        id=row["id"],
        input_sha256=before,
        **outcome,
        after=observed((args, kwargs, value), owners),
        effects=local,
    ), elapsed


def main():
    request = loads(sys.stdin.buffer.read())
    root = Path(request["root"])
    manifest, rows = request["manifest"], request["rows"]
    sys.path.insert(0, str(root))
    effects = Effects()
    # NumPy's loader can start helper processes. Initialize the dependency before
    # installing the application audit hook, only when the workload requires it.
    if b'"$f64"' in canonical(rows):
        import numpy  # noqa: F401
    sys.addaudithook(effects)
    with (
        redirect_stdout(Stream(effects, "stdout")),
        redirect_stderr(Stream(effects, "stderr")),
    ):
        function = load(root, manifest)
        if any(effects.state().values()):
            raise ValueError("Entry module produced effects at import")
        graph = (
            Graph(root, manifest["sources"]) if request["mode"] == "profile" else None
        )
        observations, times = [], []
        if request["mode"] == "memory":
            tracemalloc.start()
        for row in rows:
            observation, elapsed = observe(
                function,
                row,
                effects,
                manifest["effects"] == "pure",
                graph or nullcontext(),
            )
            observations.append(observation)
            times.append(elapsed)
        result = {"observations": observations, "elapsed_ns": times}
        if graph:
            result["graph"] = graph.report()
        if tracemalloc.is_tracing():
            result["traced_peak_bytes"] = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
        if effects.refused:
            raise ValueError("Unsupported external effect")
    sys.stdout.buffer.write(canonical(result))


if __name__ == "__main__":
    main()
