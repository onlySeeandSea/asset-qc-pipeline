"""Claude Code PostToolUse hook: run ``ruff check --fix`` on the Python file just edited.

Claude Code sends the hook input as JSON on standard input. For ``Edit`` and ``Write``
the edited file is ``tool_input.file_path``. Exit codes follow the hook contract:

* ``0``: nothing to do, or Ruff fixed everything.
* ``2``: Ruff still reports problems; stderr is shown to Claude so it can fix them.
* ``1``: the hook itself could not run Ruff (shown to the user, non-blocking).

Only the single edited ``.py`` file inside the project directory is ever passed to Ruff.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

RUFF_TIMEOUT_SECONDS = 45


def read_hook_input(stream: Any) -> dict[str, Any]:
    raw = stream.read()
    if not raw.strip():
        return {}
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def edited_file(payload: dict[str, Any]) -> str | None:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    path = tool_input.get("file_path")
    return path if isinstance(path, str) and path.strip() else None


def project_dir(payload: dict[str, Any]) -> Path:
    env_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    cwd = payload.get("cwd")
    base = env_dir or (cwd if isinstance(cwd, str) else None)
    return Path(base).resolve() if base else Path.cwd().resolve()


def ruff_command(target: Path) -> list[str]:
    ruff = shutil.which("ruff")
    prefix = [ruff] if ruff else [sys.executable, "-m", "ruff"]
    return [*prefix, "check", "--fix", "--force-exclude", str(target)]


def main() -> int:
    try:
        payload = read_hook_input(sys.stdin)
    except json.JSONDecodeError as exc:
        print(f"ruff hook: invalid hook input JSON: {exc}", file=sys.stderr)
        return 1

    file_path = edited_file(payload)
    if file_path is None:
        return 0  # Tool call without a file path: nothing to lint.

    root = project_dir(payload)
    target = Path(file_path)
    if not target.is_absolute():
        target = root / target
    target = target.resolve()

    if target.suffix != ".py":
        return 0  # Markdown, JSON, YAML, TOML and other files are never linted.
    if not target.is_file():
        return 0  # Deleted or not yet written.
    if not target.is_relative_to(root):
        return 0  # Never touch files outside this project.

    try:
        proc = subprocess.run(
            ruff_command(target),
            cwd=root,
            capture_output=True,
            text=True,
            timeout=RUFF_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError:
        print('ruff hook: Ruff is not installed. Run: pip install -e ".[dev]"', file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired:
        print(f"ruff hook: Ruff timed out on {target}", file=sys.stderr)
        return 1

    if proc.returncode == 0:
        return 0

    output = (proc.stdout + proc.stderr).strip()
    if "No module named ruff" in output:
        print('ruff hook: Ruff is not installed. Run: pip install -e ".[dev]"', file=sys.stderr)
        return 1
    rel = target.relative_to(root).as_posix()
    print(f"ruff check --fix left problems in {rel}:\n{output}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
