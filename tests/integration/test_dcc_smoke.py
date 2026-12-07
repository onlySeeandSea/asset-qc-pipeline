"""pytest wrapper for the Blender smoke script.

Skipped (and reported as skipped) when Blender is not found via ``BLENDER_EXE`` or
``PATH``. Unit tests never need Blender.
"""

from pathlib import Path

import pytest

from dcc.runner import (
    build_blender_command,
    find_executable,
    run_headless,
)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

pytestmark = pytest.mark.dcc


def require(tool: str) -> str:
    exe = find_executable(tool)
    if exe is None:
        pytest.skip(f"{tool} not found (set the {tool.upper()}_EXE env var or add it to PATH)")
    return exe


def assert_success(result) -> None:
    output = f"exit={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert result.returncode == 0, output
    assert "[smoke] PASS" in result.stdout, output


def test_blender_smoke(tmp_path: Path) -> None:
    blender = require("blender")
    report = tmp_path / "blender_smoke.json"
    command = build_blender_command(blender, HERE / "blender_smoke.py", ["--report", str(report)])
    assert_success(run_headless(command, cwd=ROOT, timeout=300))
    assert report.is_file()
