from pathlib import Path

import pytest

from core.errors import UsageError
from core.paths import discover_assets, is_portable_reference, report_path
from tests.helpers import scene
from validators.paths import PortablePathValidator


@pytest.mark.parametrize(
    "ref",
    [
        "textures/crate.png",
        "./textures/crate.png",
        "../shared/rock.usd",
        "crate%20diffuse.png",
        "data:image/png;base64,AAAA",
        "omniverse://server/library/crate.usd",
        "file:textures/crate.png",
        "",
    ],
)
def test_portable_references(ref: str) -> None:
    assert is_portable_reference(ref)


@pytest.mark.parametrize(
    "ref",
    [
        "C:/Users/artist/crate.png",
        "C:\\Users\\artist\\crate.png",
        "d:/assets/rock.usd",
        "C:",
        "\\\\server\\share\\crate.png",
        "//server/share/crate.png",
        "/home/artist/crate.png",
        "~/crate.png",
        "file:///C:/assets/crate.png",
        "file:///home/artist/crate.png",
        "file://server/share/crate.png",
    ],
)
def test_machine_specific_references(ref: str) -> None:
    assert not is_portable_reference(ref)


def test_validator_reports_each_bad_reference_once() -> None:
    refs = ("textures/ok.png", "C:/abs.png", "C:/abs.png", "/abs2.png")
    results = PortablePathValidator().validate(scene(references=refs))
    assert [r.details["reference"] for r in results if r.details] == ["C:/abs.png", "/abs2.png"]


def test_report_path_is_relative_posix(tmp_path: Path) -> None:
    asset = tmp_path / "props" / "crate.gltf"
    asset.parent.mkdir()
    asset.touch()
    assert report_path(asset, tmp_path) == "props/crate.gltf"


def test_report_path_outside_root_uses_relpath(tmp_path: Path) -> None:
    asset = tmp_path / "a" / "crate.gltf"
    asset.parent.mkdir()
    asset.touch()
    assert report_path(asset, tmp_path / "b") == "../a/crate.gltf"


def test_discover_assets(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    for name in ("b.gltf", "sub/a.usda", "notes.txt", "sub/c.GLB"):
        (tmp_path / name).touch()
    explicit = tmp_path / "notes.txt"
    found = discover_assets([tmp_path, explicit], {".gltf", ".glb", ".usda"})
    names = [p.relative_to(tmp_path).as_posix() for p in found]
    assert names == ["b.gltf", "sub/a.usda", "sub/c.GLB", "notes.txt"]


def test_discover_missing_path_is_usage_error(tmp_path: Path) -> None:
    with pytest.raises(UsageError):
        discover_assets([tmp_path / "missing"], {".gltf"})
