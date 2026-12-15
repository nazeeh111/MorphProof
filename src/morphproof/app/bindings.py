"""Standalone runtime for a reviewed build. No MorphProof installation or service required."""

from __future__ import annotations

from array import array
import builtins
from collections import Counter
from weakref import WeakKeyDictionary
import ctypes as C
from functools import wraps
import hashlib
import importlib
import inspect
import sys
import json
from pathlib import Path
from threading import RLock
from time import perf_counter_ns


class DomainError(ValueError):
    """The invocation is outside the reviewed native contract."""


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_region(module, target):
    path = Path(module.__file__).resolve()
    if _sha(path) != target["source_sha256"]:
        raise RuntimeError(
            f"Source changed for {module.__name__}. Re-run the migration."
        )


def _byte_args(arguments, copy):
    stride, row, previous, output = arguments
    if (
        type(stride) is not int
        or not 1 <= stride <= 65535
        or type(row) is not bytearray
        or output is not row
        or type(previous) not in (bytearray, bytes)
        or row is previous
        or not 0 < len(row) == len(previous) <= 2**31
    ):
        raise DomainError(
            "Expected positive stride, distinct equal nonempty rows and output is input"
        )
    view = C.c_ubyte * len(row)
    dst = view.from_buffer_copy(row) if copy else view.from_buffer(row)
    src = (
        view.from_buffer_copy(previous)
        if copy
        else (
            C.c_char_p(previous)
            if type(previous) is bytes
            else view.from_buffer(previous)
        )
    )
    return (stride, dst, src, len(row)), 3 * len(row) if copy else 0


class Registers:
    """Shared binary64 storage. The weak table never owns an application instance."""

    def __init__(self, owner, fields, lock, resident):
        self.owner, self.fields = owner, fields
        self.lock, self.resident = lock, resident
        self.buffers = WeakKeyDictionary()
        self.descriptors = (
            {key: self._field(key, i) for i, key in enumerate(fields)}
            if resident
            else {}
        )

    def _field(self, key, index):
        def read(obj):
            with self.lock:
                buf = self.buffers.get(obj)
                if buf is not None:
                    return buf[index]
                if key not in vars(obj):
                    raise AttributeError(key)
                return vars(obj)[key]

        def write(obj, value):
            with self.lock:
                if type(value) is not float:
                    raise DomainError("State fields require built-in floats")
                buf = self.buffers.get(obj)
                if buf is None:
                    vars(obj)[key] = value
                else:
                    buf[index] = value

        return property(read, write)

    def borrow(self, obj):
        if type(obj) is not self.owner:
            raise DomainError("State subclasses are outside this migration")
        buffer = self.buffers.get(obj)
        if buffer is not None:
            return buffer, 0
        values = [vars(obj)[key] for key in self.fields]
        if not all(type(v) is float for v in values):
            raise DomainError("Expected binary64 state")
        buffer = (C.c_double * len(values))(*values)
        if self.resident:
            self.buffers[obj] = buffer
        return buffer, 8 * len(values)

    def store(self, obj, buffer):
        vars(obj).update(zip(self.fields, buffer))

    def flush(self):
        for obj, buffer in list(self.buffers.items()):
            self.store(obj, buffer)
        self.buffers.clear()
        for key, descriptor in self.descriptors.items():
            if vars(self.owner).get(key) is descriptor:
                delattr(self.owner, key)


def _numbers(values, target, copy):
    if target["kind"] == "array":
        import numpy as np

        if (
            type(values) is not np.ndarray
            or values.dtype != np.float64
            or values.ndim != 1
            or not values.flags.c_contiguous
            or not values.flags.aligned
        ):
            raise DomainError(
                "Expected an aligned contiguous 1D native float64 ndarray"
            )
        if any(mode != "ignore" for mode in np.geterr().values()):
            raise DomainError(
                "Array regions require numpy.errstate(all='ignore') at the caller"
            )
        src = values.copy() if copy else values
        dst = np.empty(len(values), dtype=np.float64)
        return src, dst, src.ctypes.data, dst.ctypes.data, values.nbytes if copy else 0
    if type(values) is not list or not all(type(v) is float for v in values):
        raise DomainError("Expected list of built-in floats")
    src = array("d", values)
    dst = array("d", [0.0]) * (1 if target["scalar"] else len(values))
    return (
        src,
        dst,
        src.buffer_info()[0],
        dst.buffer_info()[0],
        8 * (len(src) + len(dst)),
    )


class Router:
    """Process-local switch. Keep using the public module and its original objects."""

    def __init__(self, directory, plan, *, measure=False):
        directory = Path(directory)
        self.lock = RLock()
        self.active = False
        self.measure = measure
        self.counts = Counter()
        self.patches = []
        self.functions = {}
        self.registers = {}
        self.streams = {}
        self.plan = plan
        self.targets = json.loads((directory / "regions.json").read_bytes())["targets"]
        receipt = json.loads((directory / "build.json").read_bytes())
        path = directory / receipt["library"]
        if (
            _sha(path) != receipt["library_sha256"]
            or _sha(directory / "port.rs") != receipt["source_sha256"]
        ):
            raise RuntimeError("Native receipt mismatch")
        # PyDLL holds the GIL while Rust borrows Python-owned memory.
        self.lib = C.PyDLL(str(path.resolve()))
        for key in plan["members"]:
            target = self.targets[key]
            if "compensated" in target and (
                sys.implementation.name != "cpython"
                or not (3, 10) <= sys.version_info[:2] <= (3, 14)
                or (sys.version_info[:2] >= (3, 12)) != target["compensated"]
            ):
                raise RuntimeError(
                    "CPython summation model differs. Regenerate for this interpreter."
                )
            module_name, name = key.split(":")
            module = importlib.import_module(module_name)
            _check_region(module, target)
            owner = module
            if target["kind"] == "state":
                owner, name = getattr(module, name), "update"
                self.registers[key] = Registers(
                    owner, target["fields"], self.lock, plan["state"] == "resident"
                )
            elif target["kind"] == "state-pipeline":
                cls = getattr(module, target["state_key"].split(":")[1])
                self.registers[key] = Registers(
                    cls, target["fields"], self.lock, plan["state"] == "resident"
                )
                self.streams[key] = module
            original = getattr(owner, name)
            if getattr(original, "__mp_router__", None) is not None:
                raise RuntimeError("The binding is already active")
            if not inspect.isfunction(original) or original.__module__ != module_name:
                raise RuntimeError("Expected the original module function")
            if list(inspect.signature(original).parameters) != target["params"]:
                raise RuntimeError("Binding signature changed")
            native = getattr(self.lib, target["symbol"])
            native.restype = C.c_int32
            native.argtypes = (
                [C.c_int64, C.c_void_p, C.c_void_p, C.c_size_t]
                if target["kind"] == "byte-loop"
                else [C.c_void_p, C.c_size_t, C.c_void_p, C.c_void_p]
            )
            if target["kind"] in ("grid", "int-reduce"):
                native.argtypes = [C.c_void_p, C.c_size_t, C.POINTER(C.c_int64)]
            self.functions[key] = native
            self.patches.append((owner, name, original, self._wrap(original, key)))

    def _wrap(self, original, key):
        signature = inspect.signature(original)
        cutoff = self.plan.get("min_native_items")
        if cutoff is not None and (
            len(self.plan["members"]) != 1
            or self.plan["batch"]
            or cutoff not in self.targets[key].get("entry_thresholds", ())
        ):
            raise ValueError("Threshold was not declared for this application entry")

        @wraps(original)
        def binding(*args, **kwargs):
            with self.lock:
                if not self.active:
                    self.counts["original:" + key] += 1
                    return original(*args, **kwargs)
                if kwargs or len(args) != len(signature.parameters):
                    args = signature.bind(*args, **kwargs).args
                if cutoff is not None and len(args[-1]) < cutoff:
                    # Decide before the operation. Never retry a failed native call.
                    self.counts["retained:" + key] += 1
                    return original(*args)
                value = self._invoke(key, args)
                self.counts["success:" + key] += 1
                return value

        binding.__mp_router__ = self
        return binding

    def _invoke(self, key, arguments):
        start = perf_counter_ns() if self.measure else 0
        copy = self.plan["transfer"] == "copy"
        kind = self.targets[key]["kind"]
        if kind == "state-pipeline":
            return self._stream(key, arguments, copy, start)
        if kind == "int-reduce":
            values = arguments[0]
            if (
                type(values) is not list
                or not 1 <= len(values) <= self.targets[key]["max_length"]
                or not all(type(x) is int for x in values)
            ):
                raise DomainError(
                    "Expected a nonempty bounded list of signed 32-bit integers"
                )
            try:
                data = array("i", values)
            except OverflowError as exc:
                raise DomainError("Expected signed 32-bit integers") from exc
            if data.itemsize != 4:
                raise DomainError("Platform requires a four-byte C int")
            ptr, n = data.buffer_info()
            moved = 4 * n
        elif kind == "grid":
            matrix = arguments[0]
            if type(matrix) is not list or not 1 <= len(matrix) <= 4096:
                raise DomainError("Expected a nonempty square boolean matrix")
            n = len(matrix)
            if len(arguments) == 2 and (
                type(arguments[1]) is not int or arguments[1] != n
            ):
                raise DomainError("Matrix width differs")
            if any(
                type(row) is not list
                or len(row) != n
                or not all(type(pixel) is bool for pixel in row)
                for row in matrix
            ):
                raise DomainError("Expected built-in boolean rows of the same width")
            data = b"".join(map(bytes, matrix))
            ptr = C.c_char_p(data)
            moved = 2 * n * n
        if kind in ("grid", "int-reduce"):
            result = C.c_int64()
            before = perf_counter_ns() if self.measure else 0
            status = self.functions[key](ptr, n, C.byref(result))
            after = perf_counter_ns() if self.measure else 0
            self.counts["crossings"] += 1
            self.counts["native:" + key] += 1
            if self.measure:
                self.counts["copied_bytes"] += moved + (0 if status else 8)
                self.counts["marshal_ns"] += before - start + perf_counter_ns() - after
                self.counts["ffi_and_rust_ns"] += after - before
            if status:
                self.counts["native_failures"] += 1
                raise RuntimeError(f"Native {kind} function failed ({status})")
            return result.value
        if self.targets[key]["kind"] != "byte-loop":
            return self._numbers(key, arguments, copy, start)
        native_args, moved = _byte_args(arguments, copy)
        before = perf_counter_ns() if self.measure else 0
        status = self.functions[key](*native_args)
        self.counts["crossings"] += 1
        after = perf_counter_ns() if self.measure else 0
        self.counts["native:" + key] += 1
        if status:
            if self.measure:
                self.counts["copied_bytes"] += 2 * len(arguments[1]) if copy else 0
                self.counts["marshal_ns"] += before - start
                self.counts["ffi_and_rust_ns"] += after - before
            self.counts["native_failures"] += 1
            raise RuntimeError(
                f"Native region failed ({status}). Operation was not retried."
            )
        if copy:
            arguments[1][:] = native_args[1]
        if self.measure:
            self.counts["copied_bytes"] += moved
            self.counts["marshal_ns"] += before - start + perf_counter_ns() - after
            self.counts["ffi_and_rust_ns"] += after - before
        return None

    def _stream(self, key, args, copy, start):
        # One registry operation. One native pass. No intermediate Python list.
        channel, values = args
        host = self.targets[key]["host"]
        registry = getattr(self.streams[key], host["registry"])
        if type(registry) is not dict or type(channel) not in (str, int):
            raise DomainError("Expected a dict with string or integer channel keys")
        if host["create"] and channel not in registry:
            if len(registry) >= host["limit"]:
                raise DomainError("Stream registry reached its declared bound")
            registry[channel] = self.registers[key].owner()
        instance = registry[channel]
        value = self._numbers(key, (instance, values), copy, start)
        if host["result"] is None:
            return value
        output = {}
        for field in host["result"]:
            out, kind = field[:2]
            output[out] = (
                channel
                if kind == "channel"
                else value
                if kind == "result"
                else getattr(instance, field[2])
            )
        return output

    def _numbers(self, key, args, copy, start):
        target = self.targets[key]
        src, dst, source, output, moved = _numbers(args[-1], target, copy)
        state = self.registers.get(key)
        buffer = None
        if state:
            buffer, packed = state.borrow(args[0])
            moved += packed
        n = len(src)
        # Rust slices need non-null aligned pointers even at length zero.
        dummy_in, dummy_out = C.c_double(), C.c_double()
        if not n:
            source = C.addressof(dummy_in)
            if not target["scalar"]:
                output = C.addressof(dummy_out)
        step = self.plan["batch"] if target.get("chunkable") else 0
        step = step or max(n, 1)
        before = perf_counter_ns() if self.measure else 0
        try:
            for offset in range(0, max(n, 1), step):
                status = self.functions[key](
                    source + 8 * offset,
                    min(step, n - offset),
                    output + 8 * offset,
                    buffer,
                )
                self.counts["crossings"] += 1
                if status:
                    break
        finally:
            after = perf_counter_ns() if self.measure else 0
            if state and not state.resident:
                state.store(args[0], buffer)
                moved += 8 * len(buffer)
        self.counts["native:" + key] += 1
        if status:
            if self.measure:
                # Inputs and committed registers crossed even on a declared
                # exception. No scalar result was unpacked.
                self.counts["copied_bytes"] += moved - (8 if target["scalar"] else 0)
                self.counts["marshal_ns"] += before - start + perf_counter_ns() - after
                self.counts["ffi_and_rust_ns"] += after - before
            error = target.get("errors", {}).get(str(status))
            if error:
                raise getattr(builtins, error[0])(error[1])
            self.counts["native_failures"] += 1
            raise RuntimeError(
                f"Native region failed ({status}). Operation was not retried."
            )
        result = (
            dst[0]
            if target["scalar"]
            else dst
            if target["kind"] == "array"
            else dst.tolist()
        )
        if self.measure:
            self.counts["copied_bytes"] += moved
            self.counts["marshal_ns"] += before - start + perf_counter_ns() - after
            self.counts["ffi_and_rust_ns"] += after - before
        # A bare sum with no terms preserves its integer start value.
        if target.get("empty_int") and n == 0 and result == 0.0:
            return 0
        return result

    def enable(self):
        with self.lock:
            if self.active:
                return self
            for owner, key, original, _ in self.patches:
                if getattr(owner, key) is not original:
                    raise RuntimeError(f"Refusing to overwrite an edit to {key}")
            for state in self.registers.values():
                if any(hasattr(state.owner, k) for k in state.descriptors):
                    raise RuntimeError("State fields overlap a class attribute")
            for state in self.registers.values():
                for name, desc in state.descriptors.items():
                    setattr(state.owner, name, desc)
            for owner, key, _, binding in self.patches:
                setattr(owner, key, binding)
            self.active = True
            return self

    def rollback(self):
        with self.lock:
            if not self.active:
                return
            for state in self.registers.values():
                state.flush()
            self.active = False
            for owner, key, original, binding in reversed(self.patches):
                if getattr(owner, key) is binding:
                    setattr(owner, key, original)

    def __enter__(self):
        return self.enable()

    def __exit__(self, *exc):
        self.rollback()
