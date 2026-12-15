"""Trusted applications only. A fresh interpreter and disposable cwd for each run."""

from __future__ import annotations

import ctypes
import importlib
import importlib.util
import inspect
import io
import os
import sys
import tracemalloc
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from weakref import WeakKeyDictionary, ref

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
    bound = inspect.signature(function).bind(*args, **kwargs)
    bound.apply_defaults()
    before = digest(canonical(observed(bound.arguments)))
    owners = []
    observed((args, kwargs), owners)
    cpu = process_time_ns()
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
    cpu = process_time_ns() - cpu
    local = effects.state()
    if pure and any(local.values()):
        raise ValueError(f"{row['id']} produced undeclared local effects")
    # A single graph relates the result to both sets of caller-owned arguments.
    return dict(
        id=row["id"],
        input_sha256=before,
        **outcome,
        # Retain originally reachable objects, including a nested mutable
        # child removed from a list that the caller could still hold.
        after=observed((args, kwargs, value, tuple(owners)), owners),
        effects=local,
    ), (elapsed, cpu)


class Registry:
    """Independent observer for live state, with weak object identity across calls."""

    def __init__(self, manifest):
        self.roots = manifest.get("state", {})
        self.ids = WeakKeyDictionary()
        self.serial = 0

    def snapshot(self):
        result = {}
        self.live = {}
        for target, spec in self.roots.items():
            module, name = target.split(":")
            mod = importlib.import_module(module)
            cls = getattr(mod, spec["class"])
            registry = getattr(mod, name)
            if type(registry) is not dict or len(registry) > spec["max_instances"]:
                raise ValueError("State registry is not a bounded dict")
            instances = {}
            for key, obj in registry.items():
                if type(key) not in (str, int) or type(obj) is not cls:
                    raise ValueError("Invalid registered key or state instance")
                if obj not in self.ids:
                    self.serial += 1
                    self.ids[obj] = self.serial
                values = [getattr(obj, field) for field in spec["fields"]]
                if not all(type(x) is float for x in values):
                    raise ValueError("Invalid register type")
                instances[key] = [self.ids[obj], values]
                class_key = module + ":" + spec["class"]
                self.live.setdefault(class_key, {})[str(self.ids[obj])] = digest(
                    canonical(observed(values))
                )
            result[target] = instances
        return observed(result)


class Receivers:
    """Observe the actual receiver during the untimed three-pass switch test.

    Record fields immediately around an update, separately from snapshots
    at the application boundary. A different object's mutation cannot count.
    Weak references preserve the caller's lifetime policy.
    """

    def __init__(self, registry, router):
        self.registry = registry
        self.methods, self.classes, self.entered, self.completed = set(), {}, {}, []
        for target, spec in registry.roots.items():
            module = target.split(":")[0]
            cls = getattr(importlib.import_module(module), spec["class"])
            method = inspect.unwrap(getattr(cls, "update", None))
            if inspect.isfunction(method):
                self.methods.add(method.__code__)
                self.classes[cls] = (module + ":" + spec["class"], spec["fields"])
        self.native = router._numbers.__code__ if router and router.registers else None

    @staticmethod
    def bits(obj, fields):
        return digest(canonical(observed([getattr(obj, field) for field in fields])))

    def __call__(self, frame, event):
        native = frame.f_code is self.native
        if not native and frame.f_code not in self.methods:
            return
        if event == "call":
            local = frame.f_locals
            obj = local["args"][0] if native else local.get("self")
            spec = self.classes.get(type(obj))
            if spec:
                name, fields = spec
                self.entered[frame] = (ref(obj), name, fields, self.bits(obj, fields))
        elif frame in self.entered:
            weak, name, fields, before = self.entered.pop(frame)
            self.completed.append(
                (weak, name, native, before, self.bits(weak(), fields))
            )

    def records(self):
        if self.entered:
            raise ValueError("Unfinished monitored update")
        rows = []
        for weak, name, native, before, after in self.completed:
            obj = weak()
            if obj is None or obj not in self.registry.ids:
                raise ValueError("Updated instance is not registered after its call")
            identity = str(self.registry.ids[obj])
            if identity not in self.registry.live.get(name, {}):
                raise ValueError("Updated instance left its registry")
            rows.append(
                dict(
                    target=name,
                    identity=identity,
                    native=native,
                    before=before,
                    after=after,
                )
            )
        self.completed.clear()
        return rows


def counters(request):
    if "candidate" not in request:
        return {}
    path = Path(request["candidate"])
    targets = loads((path / "regions.json").read_bytes())["targets"]
    lib = ctypes.PyDLL(str(path / loads((path / "build.json").read_bytes())["library"]))
    functions = {}
    for name, target in targets.items():
        fn = getattr(lib, target["symbol"] + "_count")
        fn.restype = ctypes.c_uint64
        fn.argtypes = []
        functions[name] = fn
    return functions


def install(request):
    """Load the exact standalone binding in the experiment, including reviewed edits."""
    if "candidate" not in request:
        return None
    directory = Path(request["candidate"])
    spec = importlib.util.spec_from_file_location(
        "_mp_binding", directory / "bindings.py"
    )
    module = importlib.util.module_from_spec(spec)
    # Do not allow stale bytecode after same-size repairs.
    exec(compile(Path(spec.origin).read_bytes(), spec.origin, "exec"), module.__dict__)
    return module.Router(
        directory, request["plan"], measure=request["mode"] == "profile"
    ).enable()


def peak_rss():
    try:
        import resource
    except ImportError:
        return None
    size = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return size * (1 if sys.platform == "darwin" else 1024)


def execute(request, root, effects):
    manifest, rows = request["manifest"], request["rows"]
    load_start = perf_counter_ns()
    load(root, manifest)
    load_ns = perf_counter_ns() - load_start
    registry = Registry(manifest)
    initial = registry.snapshot()
    attach_start = perf_counter_ns()
    counters_ = counters(request)
    router = install(request)
    attach_ns = perf_counter_ns() - attach_start
    if registry.snapshot() != initial:
        raise ValueError("Cutover changed initial state")
    function = load(root, manifest)
    if any(effects.state().values()):
        raise ValueError("Entry module or binding produced effects at import")
    monitor = (
        Receivers(registry, router)
        if request["mode"] == "rollback" and registry.roots
        else None
    )
    graph = (
        Graph(
            root,
            manifest["sources"],
            memory=request["mode"] == "memory",
            monitor=monitor,
        )
        if request["mode"] in ("profile", "memory", "rollback")
        else None
    )
    observations, times, cpu_times, route_history = [], [], [], []
    result = {
        "observations": observations,
        "elapsed_ns": times,
        "load_ns": load_ns,
        "attach_ns": attach_ns,
        "transitions": [],
    }

    def switch(action):
        before = registry.snapshot()
        start = perf_counter_ns()
        action()
        elapsed = perf_counter_ns() - start
        after = registry.snapshot()
        if canonical(before) != canonical(after):
            raise ValueError(
                f"State changed during {action.__name__} before any next call"
            )
        result["transitions"].append(
            dict(
                action=action.__name__,
                elapsed_ns=elapsed,
                state_sha256=digest(canonical(before)),
                live=registry.live,
            )
        )

    rollback = request.get("rollback")
    if request["mode"] == "memory":
        tracemalloc.start()
    for i, row in enumerate(rows):
        if router is not None and rollback is not None:
            if i == rollback[0]:
                switch(router.rollback)
            if i == rollback[1]:
                switch(router.enable)
        observation, elapsed = observe(
            function,
            row,
            effects,
            manifest["effects"] == "pure",
            graph or nullcontext(),
        )
        observation["state"] = registry.snapshot()
        if monitor is not None:
            result.setdefault("receivers_by_call", []).append(monitor.records())
        if rollback is not None:
            result.setdefault("live_by_call", []).append(registry.live)
        observations.append(observation)
        times.append(elapsed[0])
        cpu_times.append(elapsed[1])
        if counters_:
            route_history.append({k: n for k, fn in counters_.items() if (n := fn())})
        if router is not None:
            result.setdefault("success_by_call", []).append(
                {k[8:]: n for k, n in router.counts.items() if k.startswith("success:")}
            )
    result["cpu_ns"] = cpu_times
    if counters_:
        result["native_by_call"] = route_history
        result["abi"] = route_history[-1]
    if router is not None:
        switch(router.rollback)
        result["routes"] = dict(router.counts)
    if graph:
        result["graph"] = graph.report()
    if tracemalloc.is_tracing():
        result["traced_peak_bytes"] = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    result["peak_rss_bytes"] = peak_rss()
    if any(effects.state()["events"]):
        raise ValueError("Effects after last observation")
    return result


def main():
    request = loads(sys.stdin.buffer.read())
    root = Path(request["root"])
    effects = Effects()
    # Load only explicitly admitted, installed libraries before the staged
    # application is importable. Their startup is charged to worker time.
    dependency_ns = perf_counter_ns()
    for dependency in request["manifest"].get("dependencies", []):
        importlib.import_module(dependency)
    if b'"$f64"' in canonical(request["rows"]):
        import numpy  # noqa: F401
    dependency_ns = perf_counter_ns() - dependency_ns
    sys.path.insert(0, str(root))
    sys.addaudithook(effects)
    with (
        redirect_stdout(Stream(effects, "stdout")),
        redirect_stderr(Stream(effects, "stderr")),
    ):
        result = execute(request, root, effects)
    result["dependency_ns"] = dependency_ns
    sys.stdout.buffer.write(canonical(result))


if __name__ == "__main__":
    main()
