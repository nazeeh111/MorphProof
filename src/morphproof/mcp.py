"""A stdio MCP server for a single local development study."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

from .app.spec import digest, fields, loads
from .app.study import EDIT, _open, lock, migrate

PROTOCOL = "2025-06-18"


def tool(name, description, **properties):
    return dict(
        name=name,
        description=description,
        inputSchema=dict(
            type="object",
            properties=properties,
            required=list(properties),
            additionalProperties=False,
        ),
    )


class Session:
    """Capabilities are fixed at launch. No caller-supplied path or acceptance tool."""

    def __init__(self, root, *, editable=False, testing=False):
        self.root = Path(root).resolve()
        self.ready = False
        self.initialized = False
        filename = dict(type="string", enum=EDIT)
        self.tools = [
            tool("study", "Summarize development plans, costs and diagnostics."),
            tool(
                "evidence",
                "Read one development attempt, including its counterexample and routes.",
                generation=dict(type="integer", minimum=1),
                attempt=dict(type="integer", minimum=1),
            ),
            tool(
                "source",
                "Read the current editable implementation and its SHA-256.",
                file=filename,
            ),
        ]
        if editable:
            self.tools.append(
                tool(
                    "write_source",
                    "Save one complete development file if its digest still matches.",
                    file=filename,
                    sha256=dict(type="string"),
                    text=dict(type="string"),
                )
            )
        if testing:
            self.tools.append(
                tool(
                    "test_edits",
                    "Compile and execute the trusted edits against development probes.",
                )
            )
        _open(self.root)

    def inspect(self):
        state, manifest, _ = _open(self.root)
        builds = []
        for gen in state["generations"]:
            builds.append(
                dict(
                    index=gen["index"],
                    status=gen["status"],
                    error=gen.get("error"),
                    build_ns=gen.get("build_ns"),
                    diagnostics=gen.get("diagnostics"),
                    attempts=[
                        {
                            k: v
                            for k, v in row.items()
                            if k
                            in {
                                "status",
                                "id",
                                "plan",
                                "summary",
                                "error",
                                "wall_ns",
                                "retained_requests",
                                "violations",
                            }
                        }
                        for row in gen["attempts"]
                    ],
                )
            )
        generations = state["generations"]
        last = generations[-1]["inputs"] if generations else {}
        changed = [
            name
            for name in EDIT
            if name in last
            and self.call("source", {"file": name})["sha256"] != last[name]
        ]
        return dict(
            entry=manifest["entry"],
            implementation_changed=changed,
            decision="pending" if changed else state.get("decision"),
            selected=None if changed else state.get("selected"),
            declined=state["declined"],
            generations=builds,
        )

    def call(self, name, args):
        item = next((t for t in self.tools if t["name"] == name), None)
        if not item:
            raise ValueError("Unknown or disabled tool")
        fields(args, set(item["inputSchema"]["required"]))
        if name == "study":
            return self.inspect()
        if name == "test_edits":
            migrate(
                self.root / "application.json",
                self.root / "probe.json",
                self.root,
                resume=True,
            )
            return self.inspect()
        state, _, _ = _open(self.root)
        if name == "evidence":
            g, a = args["generation"], args["attempt"]
            if type(g) is not int or type(a) is not int or min(g, a) < 1:
                raise ValueError("Use positive generation and attempt numbers")
            try:
                return state["generations"][g - 1]["attempts"][a - 1]
            except IndexError:
                raise ValueError("Attempt does not exist") from None
        if args["file"] not in EDIT:
            raise ValueError("Choose port.rs or bindings.py")
        directory = self.root / "edit"
        path = directory / args["file"]
        if directory.is_symlink() or path.is_symlink() or not path.is_file():
            raise ValueError(
                "Expected the original edit directory and a regular source file"
            )
        if name == "source":
            data = path.read_bytes()
            return dict(text=data.decode("utf-8"), sha256=digest(data))
        text = args["text"]
        if not isinstance(text, str) or not text.strip() or len(text) > 1_000_000:
            raise ValueError("Expected 1–1000000 characters")
        with lock(self.root):
            if digest(path.read_bytes()) != args["sha256"]:
                raise ValueError("Edit conflict. Read source again.")
            with NamedTemporaryFile("wb", dir=directory, delete=False) as f:
                f.write(text.encode("utf-8"))
            try:
                if digest(path.read_bytes()) != args["sha256"]:
                    raise ValueError("Concurrent edit. Read source again.")
                os.replace(f.name, path)
            finally:
                Path(f.name).unlink(missing_ok=True)
            return dict(
                saved=path.name, sha256=digest(path.read_bytes()), verified=False
            )

    def message(self, msg):
        if (
            not isinstance(msg, dict)
            or msg.get("jsonrpc") != "2.0"
            or type(msg.get("method")) is not str
        ):
            return dict(
                jsonrpc="2.0",
                id=None,
                error=dict(code=-32600, message="Invalid request"),
            )
        action = msg["method"]
        if "id" not in msg:
            if action == "notifications/initialized" and self.initialized:
                self.ready = True
            return None
        response = dict(jsonrpc="2.0", id=msg["id"])
        if action == "initialize":
            self.initialized = True
            response["result"] = dict(
                protocolVersion=PROTOCOL,
                capabilities={"tools": {"listChanged": False}},
                serverInfo={"name": "morphproof", "version": "0.2.0"},
            )
        elif action == "ping":
            response["result"] = {}
        elif not self.ready:
            response["error"] = dict(code=-32600, message="Initialize the server first")
        elif action == "tools/list":
            response["result"] = {"tools": self.tools}
        elif action == "tools/call":
            try:
                params = msg.get("params")
                if not isinstance(params, dict):
                    raise ValueError("Missing tool parameters")
                value = self.call(params.get("name"), params.get("arguments", {}))
                content = json.dumps(value, ensure_ascii=True, allow_nan=False)
                failed = False
            except (
                ValueError,
                RuntimeError,
                OSError,
                subprocess.SubprocessError,
            ) as exc:
                content = str(exc)
                failed = True
            response["result"] = dict(
                content=[dict(type="text", text=content)], isError=failed
            )
        else:
            response["error"] = dict(code=-32601, message="Unsupported method")
        return response


def configure(commands):
    sub = commands.add_parser(
        "mcp", help="Serve one study over stdio for a coding agent"
    )
    sub.add_argument("run", type=Path)
    sub.add_argument(
        "--allow-edits",
        action="store_true",
        help="Permit hash-checked port.rs and bindings.py edits",
    )
    sub.add_argument(
        "--allow-test",
        action="store_true",
        help="Allow execution of trusted edits on development inputs",
    )

    def execute(args):
        server = Session(args.run, editable=args.allow_edits, testing=args.allow_test)
        for line in sys.stdin.buffer:
            try:
                reply = server.message(loads(line))
            except (ValueError, UnicodeError):
                reply = dict(
                    jsonrpc="2.0",
                    id=None,
                    error=dict(code=-32700, message="Parse error"),
                )
            if reply is not None:
                print(json.dumps(reply, allow_nan=False), flush=True)
        return 0

    sub.set_defaults(execute=execute)
