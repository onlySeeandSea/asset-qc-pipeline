"""DCC runner and adapter helpers that work without any DCC installed."""

import sys
from pathlib import Path

import pytest

from core.errors import AdapterError
from dcc import blender_adapter
from dcc.runner import (
    build_blender_command,
    find_executable,
    run_headless,
)

SCRIPT = Path("tests/integration/blender_smoke.py")


def test_blender_command_is_headless_and_fails_on_exceptions() -> None:
    cmd = build_blender_command("blender", SCRIPT, ["--report", "out.json"])
    assert cmd[:2] == ["blender", "--background"]
    assert "--factory-startup" in cmd
    i = cmd.index("--python-exit-code")
    assert cmd[i + 1] == "1"
    assert cmd[cmd.index("--python") + 1] == str(SCRIPT)
    assert cmd[-3:] == ["--", "--report", "out.json"]


def test_blender_command_without_args_has_no_separator() -> None:
    assert "--" not in build_blender_command("blender", SCRIPT)


def test_find_executable_prefers_env_var(tmp_path: Path) -> None:
    exe = tmp_path / "blender-custom"
    exe.write_text("", encoding="utf-8")
    assert find_executable("blender", {"BLENDER_EXE": str(exe)}) == str(exe)


def test_find_executable_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    assert find_executable("blender", {}) is None


def test_run_headless_captures_exit_code() -> None:
    result = run_headless([sys.executable, "-c", "import sys; print('hi'); sys.exit(3)"])
    assert result.returncode == 3 and not result.ok and "hi" in result.stdout


def test_run_headless_missing_executable() -> None:
    with pytest.raises(AdapterError, match="not found"):
        run_headless(["definitely-not-a-dcc-binary"])


@pytest.mark.parametrize(
    ("system", "scale", "expected"),
    [
        ("METRIC", 1.0, 1.0),
        ("METRIC", 0.01, 0.01),
        ("IMPERIAL", 0.3048, 0.3048),
        ("NONE", 1.0, None),
    ],
)
def test_blender_units(system: str, scale: float, expected: float | None) -> None:
    assert blender_adapter.blender_meters_per_unit(system, scale) == expected


def test_blender_adapter_fails_clearly_outside_blender() -> None:
    with pytest.raises(AdapterError, match="inside"):
        blender_adapter.extract_scene()
