"""QC record types and JSON report structure (see docs/requirements.md, section 4)."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

ASSET_LOAD_RULE = "ASSET_LOAD"


class Severity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"

    @property
    def rank(self) -> int:
        return _RANK[self]


_RANK = {Severity.INFO: 0, Severity.WARNING: 1, Severity.ERROR: 2}


@dataclass(frozen=True, slots=True)
class QCResult:
    """One QC record. ``asset_path``, ``rule_id``, ``severity`` and ``message`` are required."""

    asset_path: str
    rule_id: str
    severity: Severity
    message: str
    node: str | None = None
    details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "asset_path": self.asset_path,
            "rule_id": self.rule_id,
            "severity": self.severity.value,
            "message": self.message,
        }
        if self.node is not None:
            record["node"] = self.node
        if self.details:
            record["details"] = self.details
        return record


@dataclass(slots=True)
class QCReport:
    """Results of every check run on one asset."""

    asset_path: str
    results: list[QCResult] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)

    def add_check(self, rule_id: str, results: Iterable[QCResult]) -> None:
        self.checks.append(rule_id)
        self.results.extend(results)

    @property
    def failed_checks(self) -> list[str]:
        failing = {r.rule_id for r in self.results if r.severity is Severity.ERROR}
        return [rule for rule in self.checks if rule in failing]

    def count(self, severity: Severity) -> int:
        return sum(1 for r in self.results if r.severity is severity)

    def has_failures(self, fail_on: Severity = Severity.ERROR) -> bool:
        return any(r.severity.rank >= fail_on.rank for r in self.results)

    def summary(self) -> dict[str, int]:
        failed = len(self.failed_checks)
        return {
            "passed": len(self.checks) - failed,
            "failed": failed,
            "total": len(self.checks),
            "errors": self.count(Severity.ERROR),
            "warnings": self.count(Severity.WARNING),
            "infos": self.count(Severity.INFO),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_path": self.asset_path,
            "results": [r.to_dict() for r in self.results],
            "summary": self.summary(),
        }


def reports_to_dict(reports: Sequence[QCReport]) -> dict[str, Any]:
    """One report as-is; several reports as ``{"assets": [...], "summary": {...}}``."""
    if len(reports) == 1:
        return reports[0].to_dict()
    totals: dict[str, int] = {}
    for report in reports:
        for key, value in report.summary().items():
            totals[key] = totals.get(key, 0) + value
    totals["assets"] = len(reports)
    totals["assets_failed"] = sum(1 for r in reports if r.failed_checks)
    return {"assets": [r.to_dict() for r in reports], "summary": totals}


def write_json_report(data: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
