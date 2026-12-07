"""Claude Code project configuration: hook wiring and the Ruff hook's behaviour."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "ruff_post_edit.py"


def run_hook(payload: object, project: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=payload if isinstance(payload, str) else json.dumps(payload),
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_settings_wire_post_tool_use_hook() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    (entry,) = settings["hooks"]["PostToolUse"]
    assert entry["matcher"] == "Edit|Write"
    (hook,) = entry["hooks"]
    assert hook["type"] == "command"
    assert ".claude/hooks/ruff_post_edit.py" in hook["command"]


def test_skills_have_frontmatter() -> None:
    for skill in ("add-validator", "debug-headless-ci"):
        text = (ROOT / ".claude" / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
        assert text.startswith("---\n")
        assert f"name: {skill}" in text
        assert "description: Use this skill whenever" in text


def test_rules_are_path_scoped() -> None:
    adapters = (ROOT / ".claude" / "rules" / "dcc-adapters.md").read_text(encoding="utf-8")
    ci = (ROOT / ".claude" / "rules" / "ci-cd.md").read_text(encoding="utf-8")
    assert '  - "src/dcc/**/*.py"' in adapters
    assert '  - ".github/workflows/**"' in ci and '  - "Dockerfile*"' in ci


def test_claude_md_under_150_lines() -> None:
    assert len((ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()) < 150


@pytest.mark.parametrize(
    "payload",
    [
        "",
        {"tool_input": {}},
        {"tool_input": {"file_path": "README.md"}},
        {"tool_input": {"file_path": "missing.py"}},
    ],
)
def test_hook_ignores_non_python_and_missing_paths(payload: object, tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("import os\n", encoding="utf-8")
    assert run_hook(payload, tmp_path).returncode == 0


def test_hook_ignores_files_outside_project(tmp_path: Path) -> None:
    project, outside = tmp_path / "project", tmp_path / "outside.py"
    project.mkdir()
    outside.write_text("import os\n", encoding="utf-8")
    result = run_hook({"tool_input": {"file_path": str(outside)}}, project)
    assert result.returncode == 0
    assert outside.read_text(encoding="utf-8") == "import os\n"


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff not on PATH")
def test_hook_fixes_python_file(tmp_path: Path) -> None:
    target = tmp_path / "module.py"
    target.write_text("import os\n\nprint('ok')\n", encoding="utf-8")
    result = run_hook({"tool_input": {"file_path": str(target)}, "cwd": str(tmp_path)}, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "import os" not in target.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff not on PATH")
def test_hook_reports_unfixable_problems(tmp_path: Path) -> None:
    target = tmp_path / "module.py"
    target.write_text("print(undefined_name)\n", encoding="utf-8")
    result = run_hook({"tool_input": {"file_path": "module.py"}}, tmp_path)
    assert result.returncode == 2
    assert "undefined_name" in result.stderr
