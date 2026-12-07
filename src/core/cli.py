"""``asset-qc`` command-line interface (composition root).

This is the only place where file-format adapters, the validator registry and the
pipeline are wired together. It imports ``dcc.formats`` for glTF and OpenUSD loading,
which does not touch any DCC application API.

Exit codes: 0 = passed, 1 = QC failure (error-level records), 2 = usage error.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from core import __version__
from core.config import MeshPolicy, ValidationConfig
from core.errors import UsageError
from core.paths import discover_assets
from core.pipeline import (
    EXIT_USAGE,
    PipelineOptions,
    build_validators,
    exit_code,
    validate_asset,
)
from validators import QCReport, Severity, default_registry
from validators.report import reports_to_dict, write_json_report


def _rule_list(value: str) -> tuple[str, ...]:
    return tuple(item.strip().upper() for item in value.split(",") if item.strip())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="asset-qc", description="Headless 3D asset QC for OpenUSD and glTF assets."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    val = sub.add_parser("validate", help="validate asset files or directories")
    val.add_argument("paths", nargs="+", type=Path, help="asset files or directories")
    val.add_argument("-o", "--output", type=Path, help="write the JSON QC report here")
    val.add_argument("--json", action="store_true", help="print the JSON report to stdout")
    val.add_argument(
        "--root", type=Path, default=None, help="base for relative report paths (default: cwd)"
    )
    val.add_argument("--rules", type=_rule_list, help="comma-separated rule ids to run")
    val.add_argument("--exclude", type=_rule_list, default=(), help="rule ids to skip")
    val.add_argument(
        "--mesh-policy",
        choices=[p.value for p in MeshPolicy],
        default=MeshPolicy.CLOSED.value,
        help="closed: boundary edges are errors; open: boundary edges allowed",
    )
    val.add_argument("--triangle-budget", type=int, default=None, help="override the budget")
    val.add_argument(
        "--fail-on",
        choices=["error", "warning"],
        default="error",
        help="lowest severity that makes the run fail (default: error)",
    )

    site = sub.add_parser("site", help="build the walkthrough site and 3D QC viewer")
    site.add_argument("paths", nargs="+", type=Path, help="asset files or directories")
    site.add_argument(
        "--out", type=Path, default=Path("site"), help="output folder (default: site)"
    )
    site.add_argument(
        "--root", type=Path, default=None, help="base for relative report paths (default: cwd)"
    )
    site.add_argument(
        "--mesh-policy",
        choices=[p.value for p in MeshPolicy],
        default=MeshPolicy.CLOSED.value,
    )

    serve = sub.add_parser("serve", help="run the QC review tickets web app (CRUD)")
    serve.add_argument("--db", type=Path, default=Path("qc-tickets.db"), help="SQLite file")
    serve.add_argument("--assets", type=Path, default=None, help="asset folder for Run QC")
    serve.add_argument("--root", type=Path, default=None, help="base for relative asset paths")
    serve.add_argument("--host", default="127.0.0.1", help="default: 127.0.0.1 (this PC only)")
    serve.add_argument("--port", type=int, default=8000)

    sub.add_parser("list-rules", help="list registered validators")
    return parser


def _print_summary(reports: Sequence[QCReport]) -> None:
    for report in reports:
        summary = report.summary()
        status = "FAIL" if report.failed_checks else "PASS"
        print(
            f"{status}  {report.asset_path}  "
            f"({summary['passed']}/{summary['total']} checks passed, "
            f"{summary['errors']} errors, {summary['warnings']} warnings)"
        )
        for result in report.results:
            where = f" [{result.node}]" if result.node else ""
            print(f"      {result.severity.value:<7} {result.rule_id}{where}: {result.message}")


def run_validate(args: argparse.Namespace) -> int:
    from dcc.formats import default_loader_registry  # composition root wiring

    if args.triangle_budget is not None and args.triangle_budget < 0:
        raise UsageError("--triangle-budget must be zero or positive")
    config = ValidationConfig(mesh_policy=MeshPolicy(args.mesh_policy))
    if args.triangle_budget is not None:
        config = replace(config, triangle_budget=args.triangle_budget)
    options = PipelineOptions(
        config=config,
        include=args.rules,
        exclude=tuple(args.exclude),
        fail_on=Severity(args.fail_on.upper()),
        root=args.root or Path.cwd(),
    )
    validators = build_validators(options)
    loaders = default_loader_registry()
    assets = discover_assets(args.paths, loaders.extensions)
    if not assets:
        raise UsageError("No supported assets found (.usd, .usda, .usdc, .gltf, .glb).")

    reports = [validate_asset(a, loaders, validators, options.root) for a in assets]
    data = reports_to_dict(reports)
    if args.output:
        write_json_report(data, args.output)
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        _print_summary(reports)
        if args.output:
            print(f"QC report written to {args.output.as_posix()}")
    return exit_code(reports, options.fail_on)


def run_site(args: argparse.Namespace) -> int:
    from core.site import build_site

    config = ValidationConfig(mesh_policy=MeshPolicy(args.mesh_policy))
    reports = build_site(args.paths, args.out, root=args.root or Path.cwd(), config=config)
    if not reports:
        raise UsageError("No supported assets found (.usd, .usda, .usdc, .gltf, .glb).")
    failed = sum(1 for r in reports if r.failed_checks)
    print(f"Site written to {args.out.as_posix()}/: index.html (how it works), viewer.html (3D)")
    print(f"{len(reports)} assets: {len(reports) - failed} passed, {failed} failed")
    return 0  # the viewer is a report; use `asset-qc validate` as the pass/fail gate


def run_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn

        from tracker.api import create_app
    except ImportError as exc:
        raise UsageError('The web app needs the app extra: pip install -e ".[app]"') from exc
    if args.assets is not None and not args.assets.is_dir():
        raise UsageError(f"--assets is not a folder: {args.assets}")
    app = create_app(args.db, assets_dir=args.assets, root=args.root)
    print(f"QC review tickets: http://{args.host}:{args.port}  (database: {args.db.as_posix()})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def run_list_rules() -> int:
    for rule_id in default_registry.rule_ids:
        print(f"{rule_id:<18} {default_registry.get(rule_id).description}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        if args.command == "validate":
            return run_validate(args)
        if args.command == "site":
            return run_site(args)
        if args.command == "serve":
            return run_serve(args)
        return run_list_rules()
    except UsageError as exc:
        print(f"asset-qc: error: {exc}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
