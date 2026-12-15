"""CLI for the development, evaluation and release phases."""

from __future__ import annotations

import json
from pathlib import Path

from .survey import configure as survey_commands


def _migrate(args):
    from .study import migrate

    result = migrate(
        args.application,
        args.workload,
        args.output,
        strategy=args.strategy,
        budget=args.plans,
        resume=args.resume,
        prepare_only=args.prepare_only,
    )
    attempts = result["generations"][-1]["attempts"] if result["generations"] else []
    print(
        json.dumps(
            dict(
                decision=result["decision"],
                selected=result["selected"],
                reason=result["reason"],
                report=str(args.output / "study.json"),
                attempts=[
                    {
                        k: v
                        for k, v in a.items()
                        if k
                        in (
                            "id",
                            "status",
                            "plan",
                            "summary",
                            "error",
                            "coverage_gaps",
                            "retained_requests",
                            "violations",
                        )
                    }
                    for a in attempts
                ],
            ),
            indent=2,
        )
    )
    return int(
        bool(attempts) and not any(t["status"] == "compatible" for t in attempts)
    )


def _accept(args):
    from .study import accept

    result = accept(args.run, args.workload, args.output)
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k
                in (
                    "status",
                    "decision",
                    "plan",
                    "summary",
                    "error",
                    "purpose",
                    "coverage_gaps",
                    "retained_requests",
                    "violations",
                    "rollback",
                    "routes",
                )
            },
            indent=2,
        )
    )
    return int(result["status"] != "compatible")


def _compare(args):
    from .comparison import compare

    result = compare(args.run, args.alternative, args.output, preload=args.preload)
    keys = (
        "status",
        "advice",
        "roles",
        "plan",
        "summary",
        "violations",
        "failed_side",
        "error",
    )
    print(json.dumps({k: result[k] for k in keys if k in result}, indent=2))
    return int(result["status"] != "compatible")


def _package(args):
    from .delivery import package

    result = package(args.run, args.evaluation, args.output)
    print(
        json.dumps(
            dict(output=str(args.output), plan=result["plan"], abi=result["abi"]),
            indent=2,
        )
    )
    return 0


def configure(commands):
    survey_commands(commands)
    migrate = commands.add_parser(
        "migrate", help="Build, challenge and measure alternative Python regions"
    )
    migrate.add_argument("application", type=Path)
    migrate.add_argument(
        "--workload", type=Path, required=True, help="Development inputs only"
    )
    migrate.add_argument(
        "--strategy",
        choices=[
            "joint",
            "fixed",
            "hottest",
            "outermost",
            "ranked-self",
            "ranked-outer",
            "split",
            "original",
            "no-batch",
            "no-threshold",
            "copy",
            "host",
        ],
        default="joint",
    )
    migrate.add_argument(
        "--plans", type=int, default=6, help="Maximum partitions to time per build"
    )
    migrate.add_argument(
        "--resume",
        action="store_true",
        help="Keep the original budget and strategy. Rebuild edits in edit/",
    )
    migrate.add_argument(
        "--prepare-only",
        action="store_true",
        help="Survey and emit editable source without executing the candidate",
    )
    migrate.set_defaults(execute=_migrate)
    accept = commands.add_parser(
        "accept",
        help="Freeze one selection, compare fresh inputs and exercise rollback",
    )
    accept.add_argument("run", type=Path)
    accept.add_argument("--workload", type=Path, required=True)
    accept.set_defaults(execute=_accept)
    package = commands.add_parser(
        "package", help="Export the accepted opt-in overlay and offline replay"
    )
    package.add_argument("run", type=Path)
    package.add_argument("--evaluation", type=Path, required=True)
    package.set_defaults(execute=_package)
    compare = commands.add_parser(
        "compare", help="Measure a library alternative against the development choice"
    )
    compare.add_argument("run", type=Path)
    compare.add_argument(
        "--alternative",
        type=Path,
        required=True,
        help="Trusted replacement for the entry module",
    )
    compare.add_argument(
        "--preload",
        action="append",
        default=[],
        help="Additional supported numerical dependency, repeatable",
    )
    compare.set_defaults(execute=_compare)
    for cmd in [migrate, accept, package, compare]:
        cmd.add_argument("-o", "--output", type=Path, required=True)
