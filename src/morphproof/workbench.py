"""Render portable evidence as data. Never run the application while displaying a study."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .app.spec import digest, loads


def render(run, evaluation=None, *, comparison=None):
    root = Path(run).resolve()

    def read(name):
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or linked evidence: {name}")
        return path.read_bytes()

    raw = read("study.json")
    data = dict(
        study=loads(raw),
        application=loads(read("application.json")),
        survey=loads(read("survey.json")),
        plans=loads(read("plans.json")),
        sources={
            name: read("edit/" + name).decode("utf-8")
            for name in ("port.rs", "bindings.py")
        },
    )
    builds = data["study"].get("generations", [])
    last = builds[-1].get("inputs", {}) if builds else {}
    data["implementation_changed"] = [
        name
        for name, source in data["sources"].items()
        if name in last and digest(source.encode("utf-8")) != last[name]
    ]
    if comparison:
        folder = Path(comparison)
        report = loads((folder / "comparison.json").read_bytes())
        if (
            report.get("study_sha256") != digest(raw)
            or report.get("purpose") != "development"
            or report.get("alternative_sha256")
            != digest((folder / "alternative.py").read_bytes())
        ):
            raise ValueError(
                "Alternative module changed or comparison is for a different study"
            )
        data["comparison"] = report
    if evaluation:
        location = Path(evaluation)
        freeze = loads((location / "freeze.json").read_bytes())
        if freeze.get("study_sha256") != digest(raw):
            raise ValueError("Evaluation is from a different study")
        report = loads((location / "acceptance.json").read_bytes())
        if report["plan"] != freeze["plan"]:
            raise ValueError("Evaluation selection changed")
        log = root / "exposures.json"
        if "exposure" in report or log.exists():
            entries = loads(read("exposures.json"))
            index = report.get("exposure")
            if (
                type(index) is not int
                or not 1 <= index <= len(entries)
                or entries[index - 1].get("receipt")
                != digest((location / "acceptance.json").read_bytes())
            ):
                raise ValueError("Evaluation receipt no longer matches this study")
        data["acceptance"] = report
    template = Path(__file__).with_name("workbench.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False).replace(
        "<", r"\u003c"
    )
    output = root / "workbench.html"
    if output.is_symlink():
        raise ValueError("Refusing linked workbench output")
    output.write_text(
        template.replace("__MORPHPROOF_DATA__", payload), encoding="utf-8"
    )
    return output


def serve(path, port):
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ("/", "/workbench.html"):
                self.send_error(404)
                return
            content = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    with ThreadingHTTPServer(("127.0.0.1", port), Page) as http:
        print(f"http://127.0.0.1:{http.server_port}/", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


def configure(commands):
    sub = commands.add_parser(
        "workbench",
        help="Inspect application plans, trials, edits and validation offline",
    )
    sub.add_argument("run", type=Path)
    sub.add_argument("--evaluation", type=Path)
    sub.add_argument("--comparison", type=Path, help="Advisory comparison directory")
    sub.add_argument("--serve", action="store_true")
    sub.add_argument("--port", type=int, default=8766)

    def execute(args):
        path = render(args.run, args.evaluation, comparison=args.comparison)
        print(path)
        if args.serve:
            serve(path, args.port)
        return 0

    sub.set_defaults(execute=execute)
