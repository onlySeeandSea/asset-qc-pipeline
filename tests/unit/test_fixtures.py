"""Fixture policy: small, procedural, reproducible, no heavy DCC binaries."""

from pathlib import Path

from tests.fixtures.generate_fixtures import generate

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ASSETS = FIXTURES / "assets"


def test_fixtures_are_below_one_megabyte() -> None:
    files = [p for p in FIXTURES.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    assert files
    too_big = [p.name for p in files if p.stat().st_size >= 1_000_000]
    assert too_big == []


def test_no_heavy_binary_fixtures() -> None:
    root = FIXTURES.parent.parent
    heavy = {".blend", ".fbx", ".ma", ".mb", ".hip"}
    found = [p for p in (root / "tests").rglob("*") if p.suffix.lower() in heavy]
    assert found == []


def test_committed_fixtures_match_generator(tmp_path: Path) -> None:
    written = generate(tmp_path)
    for path in written:
        committed = ASSETS / path.relative_to(tmp_path)
        assert committed.exists(), f"run tests/fixtures/generate_fixtures.py: {committed} missing"
        assert committed.read_bytes() == path.read_bytes(), f"{committed.name} is stale"
