"""Architecture enforcement via AST inspection.

``src/core/`` and ``src/validators/`` must never import DCC application APIs
(``bpy``, ``maya``, ``hou``), directly or through a DCC adapter module.
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
FORBIDDEN_ROOTS = {"bpy", "bmesh", "mathutils", "maya", "pymel", "hou", "PySide2", "PySide6"}
DCC_ADAPTERS = {"dcc.blender_adapter"}


def imported_modules(path: Path) -> set[str]:
    """Every module name imported anywhere in the file (including inside functions)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name | ast.Attribute)
            and getattr(node.func, "id", getattr(node.func, "attr", ""))
            in {"__import__", "import_module"}
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            names.add(node.args[0].value)
    return names


def python_files(package: str) -> list[Path]:
    files = sorted((SRC / package).rglob("*.py"))
    assert files, f"no Python files found in src/{package}"
    return files


@pytest.mark.parametrize("package", ["core", "validators", "tracker"])
def test_no_dcc_imports(package: str) -> None:
    violations = [
        f"{path.relative_to(SRC).as_posix()}: {name}"
        for path in python_files(package)
        for name in sorted(imported_modules(path))
        if name.split(".")[0] in FORBIDDEN_ROOTS or name in DCC_ADAPTERS
    ]
    assert violations == [], "DCC imports outside src/dcc/:\n" + "\n".join(violations)


def test_validators_do_not_import_dcc_package() -> None:
    violations = [
        f"{path.name}: {name}"
        for path in python_files("validators")
        for name in imported_modules(path)
        if name == "dcc" or name.startswith("dcc.")
    ]
    assert violations == []


def test_dcc_imports_are_inside_functions() -> None:
    """Adapters may import DCC APIs only lazily, so ``import dcc.x`` works anywhere."""
    for path in python_files("dcc"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Import | ast.ImportFrom):
                module = node.module if isinstance(node, ast.ImportFrom) else node.names[0].name
                root = (module or "").split(".")[0]
                assert root not in FORBIDDEN_ROOTS | {"pxr"}, (
                    f"{path.name} imports {module} at top level"
                )


def test_detector_catches_violations(tmp_path: Path) -> None:
    sample = tmp_path / "bad.py"
    sample.write_text(
        "import os\nfrom maya import cmds\ndef f():\n    import bpy\n    __import__('hou')\n",
        encoding="utf-8",
    )
    found = imported_modules(sample)
    assert {"maya", "bpy", "hou"} <= {n.split(".")[0] for n in found}
