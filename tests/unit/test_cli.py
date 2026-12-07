"""CLI behaviour and real process exit codes."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from core.cli import main
from tests.fixtures.gltf_builder import grid, prop_asset

ROOT = Path(__file__).resolve().parents[2]
VALID = ROOT / "tests" / "fixtures" / "assets" / "valid"
INVALID = ROOT / "tests" / "fixtures" / "assets" / "invalid"


def test_valid_fixtures_exit_zero(tmp_path: Path) -> None:
    out = tmp_path / "qc.json"
    assert main(["validate", str(VALID), "--output", str(out), "--root", str(ROOT)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["summary"]["errors"] == 0
    assert all(a["asset_path"].startswith("tests/fixtures/assets/valid/") for a in data["assets"])


@pytest.mark.parametrize("fixture", sorted(INVALID.glob("*.gltf")), ids=lambda p: p.name)
def test_each_invalid_fixture_exits_one(fixture: Path, tmp_path: Path) -> None:
    out = tmp_path / "qc.json"
    assert main(["validate", str(fixture), "-o", str(out), "--root", str(ROOT)]) == 1
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["summary"]["failed"] >= 1
    assert any(r["severity"] == "ERROR" for r in data["results"])


def test_expected_rule_per_invalid_fixture(tmp_path: Path) -> None:
    out = tmp_path / "qc.json"
    main(["validate", str(INVALID), "-o", str(out), "--root", str(ROOT)])
    failing = {
        Path(a["asset_path"]).name: {r["rule_id"] for r in a["results"]}
        for a in json.loads(out.read_text(encoding="utf-8"))["assets"]
    }
    assert failing == {
        "absolute_texture_path.gltf": {"PATH_PORTABILITY"},
        "bad_names.gltf": {"NODE_NAMING"},
        "non_manifold.gltf": {"GEOM_MANIFOLD"},
        "open_mesh.gltf": {"GEOM_MANIFOLD"},
        "unfrozen_transforms.gltf": {"XFORM_FROZEN"},
    }


def test_over_budget_asset_generated_at_test_time(tmp_path: Path) -> None:
    builder, roots = prop_asset(geometry=grid(159))  # 50,562 triangles
    asset = builder.write_glb(tmp_path / "big.glb", roots)
    assert asset.stat().st_size < 1_000_000
    out = tmp_path / "qc.json"
    code = main(["validate", str(asset), "-o", str(out), "--mesh-policy", "open"])
    assert code == 1
    rules = {r["rule_id"] for r in json.loads(out.read_text(encoding="utf-8"))["results"]}
    assert rules == {"TRI_BUDGET"}


def test_triangle_budget_override(tmp_path: Path) -> None:
    asset = tmp_path / "crate.gltf"
    prop_asset()[0].write_gltf(asset, [1])
    assert main(["validate", str(asset), "--triangle-budget", "11"]) == 1
    assert main(["validate", str(asset), "--triangle-budget", "12"]) == 0


def test_rules_filter(tmp_path: Path) -> None:
    out = tmp_path / "qc.json"
    code = main(
        ["validate", str(INVALID / "bad_names.gltf"), "--rules", "tri_budget", "-o", str(out)]
    )
    assert code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["summary"]["total"] == 1


def test_unsupported_and_corrupt_files_are_load_errors(tmp_path: Path) -> None:
    (tmp_path / "notes.fbx").write_text("not supported", encoding="utf-8")
    (tmp_path / "broken.gltf").write_text("{ not json", encoding="utf-8")
    out = tmp_path / "qc.json"
    code = main(
        ["validate", str(tmp_path / "notes.fbx"), str(tmp_path / "broken.gltf"), "-o", str(out)]
    )
    assert code == 1
    for asset in json.loads(out.read_text(encoding="utf-8"))["assets"]:
        (record,) = asset["results"]
        assert record["rule_id"] == "ASSET_LOAD"
        assert record["severity"] == "ERROR"


def test_usage_errors_exit_two(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", str(tmp_path / "missing")]) == 2
    (tmp_path / "empty").mkdir()
    assert main(["validate", str(tmp_path / "empty")]) == 2
    assert main(["validate", str(VALID), "--rules", "NOPE"]) == 2
    assert "error" in capsys.readouterr().err


def test_json_to_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", str(VALID / "prp_crate.gltf"), "--json", "--root", str(ROOT)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["asset_path"] == "tests/fixtures/assets/valid/prp_crate.gltf"


def test_list_rules(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list-rules"]) == 0
    assert "NODE_NAMING" in capsys.readouterr().out


@pytest.mark.parametrize(("target", "expected"), [(VALID, 0), (INVALID, 1)])
def test_real_process_exit_code(target: Path, expected: int) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "core", "validate", str(target)],
        cwd=ROOT,
        env={"PYTHONPATH": str(ROOT / "src"), "PATH": ""},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == expected, proc.stdout + proc.stderr
