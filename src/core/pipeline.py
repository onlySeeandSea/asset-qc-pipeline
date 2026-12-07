"""Pipeline orchestration: load assets, run validators, build reports, decide exit codes."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from core.config import ValidationConfig
from core.errors import AdapterError
from core.loaders import LoaderRegistry
from core.paths import report_path
from core.scene import Scene
from validators import BaseValidator, QCReport, QCResult, Severity, default_registry
from validators.registry import ValidatorRegistry
from validators.report import ASSET_LOAD_RULE

log = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_QC_FAILED = 1
EXIT_USAGE = 2


@dataclass(frozen=True, slots=True)
class PipelineOptions:
    config: ValidationConfig = field(default_factory=ValidationConfig)
    include: tuple[str, ...] | None = None
    exclude: tuple[str, ...] = ()
    fail_on: Severity = Severity.ERROR
    root: Path = field(default_factory=Path.cwd)


def build_validators(
    options: PipelineOptions, registry: ValidatorRegistry = default_registry
) -> list[BaseValidator]:
    return registry.create(options.config, include=options.include, exclude=options.exclude)


def validate_scene(scene: Scene, validators: Sequence[BaseValidator]) -> QCReport:
    """Run every validator on an already-normalized scene."""
    report = QCReport(asset_path=scene.asset_path)
    for validator in validators:
        try:
            results = validator.validate(scene)
        except Exception as exc:  # a validator bug must fail the asset, not the whole run
            log.exception("Validator %s crashed on %s", validator.rule_id, scene.asset_path)
            results = [
                validator.result(
                    scene, f"Validator {validator.rule_id} crashed: {type(exc).__name__}: {exc}"
                )
            ]
        report.add_check(validator.rule_id, results)
    return report


def load_failure_report(asset_path: str, message: str) -> QCReport:
    report = QCReport(asset_path=asset_path)
    report.add_check(
        ASSET_LOAD_RULE,
        [QCResult(asset_path, ASSET_LOAD_RULE, Severity.ERROR, message)],
    )
    return report


def validate_asset(
    path: Path,
    loaders: LoaderRegistry,
    validators: Sequence[BaseValidator],
    root: Path,
) -> QCReport:
    """Load one asset file through its adapter and validate it."""
    asset_path = report_path(path, root)
    try:
        scene = loaders.load(path, asset_path)
    except AdapterError as exc:
        log.error("Could not load %s: %s", asset_path, exc)
        return load_failure_report(asset_path, str(exc))
    except OSError as exc:
        log.error("Could not read %s: %s", asset_path, exc)
        return load_failure_report(asset_path, f"Could not read asset: {exc.strerror or exc}")
    return validate_scene(scene, validators)


def exit_code(reports: Sequence[QCReport], fail_on: Severity = Severity.ERROR) -> int:
    """``1`` when any record is at or above ``fail_on``, else ``0``."""
    return EXIT_QC_FAILED if any(r.has_failures(fail_on) for r in reports) else EXIT_OK
