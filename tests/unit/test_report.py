import json
from pathlib import Path

from core.pipeline import exit_code, validate_scene
from tests.helpers import ASSET, node, scene, valid_scene
from validators import Severity, default_registry
from validators.report import QCReport, QCResult, reports_to_dict, write_json_report

REQUIRED_FIELDS = {"asset_path", "rule_id", "severity", "message"}


def failing_report() -> QCReport:
    return validate_scene(scene(node("bad_name"), up_axis="Z"), default_registry.create())


def test_report_structure_matches_requirements() -> None:
    data = failing_report().to_dict()
    assert set(data) == {"asset_path", "results", "summary"}
    assert data["asset_path"] == ASSET
    assert data["results"], "expected failures"
    for record in data["results"]:
        assert set(record) >= REQUIRED_FIELDS
        assert record["asset_path"] == ASSET
        assert record["severity"] in {"INFO", "WARNING", "ERROR"}


def test_summary_counts_checks() -> None:
    summary = failing_report().summary()
    assert summary["total"] == len(default_registry)
    assert summary["failed"] == 2  # COORD_UP_AXIS and NODE_NAMING
    assert summary["passed"] == summary["total"] - 2
    assert summary["errors"] == 2


def test_clean_scene_has_empty_results() -> None:
    data = validate_scene(valid_scene(), default_registry.create()).to_dict()
    assert data["results"] == []
    assert data["summary"]["failed"] == 0


def test_optional_fields_omitted_when_empty() -> None:
    record = QCResult(ASSET, "X", Severity.INFO, "m").to_dict()
    assert set(record) == REQUIRED_FIELDS


def test_batch_report_structure() -> None:
    good = validate_scene(valid_scene(), default_registry.create())
    data = reports_to_dict([good, failing_report()])
    assert len(data["assets"]) == 2
    assert data["summary"]["assets"] == 2
    assert data["summary"]["assets_failed"] == 1
    assert data["summary"]["errors"] == 2


def test_report_is_json_serializable(tmp_path: Path) -> None:
    target = tmp_path / "reports" / "qc.json"
    write_json_report(failing_report().to_dict(), target)
    loaded = json.loads(target.read_text(encoding="utf-8"))
    assert loaded["summary"]["errors"] == 2


def test_exit_code_behaviour() -> None:
    good = validate_scene(valid_scene(), default_registry.create())
    assert exit_code([good]) == 0
    assert exit_code([good, failing_report()]) == 1

    warning_only = QCReport(ASSET)
    warning_only.add_check("W", [QCResult(ASSET, "W", Severity.WARNING, "careful")])
    assert exit_code([warning_only]) == 0
    assert exit_code([warning_only], fail_on=Severity.WARNING) == 1


def test_crashing_validator_becomes_error_record() -> None:
    class Boom(default_registry.get("NODE_NAMING")):  # type: ignore[misc,valid-type]
        def validate(self, scene):
            raise RuntimeError("bug")

    report = validate_scene(valid_scene(), [Boom()])
    (record,) = report.results
    assert record.severity is Severity.ERROR
    assert "crashed" in record.message
    assert exit_code([report]) == 1
