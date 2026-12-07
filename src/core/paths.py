"""Asset path resolution and portability checks.

Reports always carry relative POSIX paths so they are identical on Windows, Linux and
CI runners. No function here assumes a drive letter or machine-specific location.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from urllib.parse import unquote, urlparse

from core.errors import UsageError

_DRIVE_LETTER = re.compile(r"^[A-Za-z]:([\\/]|$)")
_URI_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]+):")


def report_path(path: Path, root: Path) -> str:
    """Path of ``path`` relative to ``root`` with ``/`` separators.

    Falls back to ``os.path.relpath`` (``../x``) and finally to the bare file name when
    the two paths share no common base (different Windows drives).
    """
    resolved = path.resolve()
    base = root.resolve()
    try:
        return resolved.relative_to(base).as_posix()
    except ValueError:
        pass
    try:
        return Path(os.path.relpath(resolved, base)).as_posix()
    except ValueError:
        return resolved.name


def discover_assets(inputs: Sequence[Path], extensions: Iterable[str]) -> list[Path]:
    """Expand files and directories into a sorted, de-duplicated list of asset files.

    Files given explicitly are kept even with an unsupported extension, so the run
    reports them as ``ASSET_LOAD`` errors instead of silently skipping them. Directories
    are searched recursively for the supported ``extensions`` only.
    """
    wanted = {ext.lower() for ext in extensions}
    found: dict[Path, None] = {}
    for item in inputs:
        if item.is_file():
            found[item] = None
        elif item.is_dir():
            for candidate in sorted(item.rglob("*")):
                if candidate.is_file() and candidate.suffix.lower() in wanted:
                    found[candidate] = None
        else:
            raise UsageError(f"Path does not exist: {item}")
    return list(found)


def is_portable_reference(reference: str) -> bool:
    """True when an external reference is relative or a resolver identifier.

    Rejected: absolute POSIX paths, Windows drive letters, UNC paths, ``~`` home paths and
    ``file:`` URIs pointing at absolute locations. Embedded ``data:`` URIs and other URI
    schemes (asset resolver identifiers such as ``omniverse://``) are accepted.
    """
    ref = unquote(reference.strip())
    if not ref or ref.startswith("data:"):
        return True
    if _DRIVE_LETTER.match(ref) or ref.startswith(("\\\\", "//", "/", "\\", "~")):
        return False
    scheme = _URI_SCHEME.match(ref)
    if scheme:
        if scheme.group(1).lower() != "file":
            return True
        parsed = urlparse(ref)
        return not (parsed.netloc or parsed.path.startswith("/"))
    return True
