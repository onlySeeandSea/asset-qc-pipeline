"""Build and run headless Blender command lines. Imports no DCC module.

All Blender commands get ``--background`` and ``--python-exit-code 1`` so that a Python
exception inside Blender fails the process instead of exiting 0.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from core.errors import AdapterError

log = logging.getLogger(__name__)

EXECUTABLES: dict[str, tuple[str, tuple[str, ...]]] = {
    # tool: (environment variable, names searched on PATH)
    "blender": ("BLENDER_EXE", ("blender",)),
}


@dataclass(frozen=True, slots=True)
class HeadlessResult:
    command: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def find_executable(tool: str, environ: Mapping[str, str] | None = None) -> str | None:
    """Resolve a DCC executable: the tool's env var first, then ``PATH``."""
    env_var, names = EXECUTABLES[tool]
    env = os.environ if environ is None else environ
    configured = env.get(env_var)
    if configured:
        return configured if Path(configured).is_file() else shutil.which(configured)
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def build_blender_command(
    blender: str,
    script: Path,
    script_args: Sequence[str] = (),
    *,
    factory_startup: bool = True,
) -> list[str]:
    command = [blender, "--background"]
    if factory_startup:
        command.append("--factory-startup")
    command += ["--python-exit-code", "1", "--python", str(script)]
    if script_args:
        command += ["--", *script_args]
    return command


def run_headless(
    command: Sequence[str],
    *,
    timeout: float = 600.0,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> HeadlessResult:
    """Run a headless DCC command and capture its output. Never opens a GUI."""
    log.info("Running headless: %s", " ".join(command))
    try:
        proc = subprocess.run(
            list(command),
            cwd=cwd,
            env=dict(env) if env is not None else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise AdapterError(f"DCC executable not found: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise AdapterError(f"Headless run timed out after {timeout:g}s: {command[0]}") from exc
    return HeadlessResult(tuple(command), proc.returncode, proc.stdout, proc.stderr)
