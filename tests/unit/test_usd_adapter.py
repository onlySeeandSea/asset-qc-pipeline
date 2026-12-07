"""OpenUSD adapter tests.

The pure conversion helpers are always tested. Tests that open real stages need the
optional ``usd-core`` package and are skipped (not silently passed) without it.
"""

from pathlib import Path

import pytest

from core.errors import AdapterError
from core.mathutil import rotation_angle_degrees
from dcc.usd_adapter import decompose_row_vector_matrix, faces_from_counts, load_usd

USD = Path(__file__).resolve().parents[1] / "fixtures" / "assets" / "usd"


def has_pxr() -> bool:
    try:
        import pxr  # noqa: F401
    except ImportError:
        return False
    return True


needs_usd = pytest.mark.skipif(
    not has_pxr(), reason="usd-core not installed (pip install -e .[usd])"
)


def test_faces_from_counts() -> None:
    assert faces_from_counts([3, 4], [0, 1, 2, 2, 3, 4, 5]) == ((0, 1, 2), (2, 3, 4, 5))


def test_faces_from_counts_mismatch() -> None:
    with pytest.raises(AdapterError, match="faceVertexCounts"):
        faces_from_counts([3, 3], [0, 1, 2])


def test_decompose_row_vector_matrix() -> None:
    # USD row-vector matrix: 90 deg about Z, scale 3, translate (1, 2, 3).
    rows = [[0, 3, 0, 0], [-3, 0, 0, 0], [0, 0, 3, 0], [1, 2, 3, 1]]
    translation, rotation, scale = decompose_row_vector_matrix(rows)
    assert translation == (1, 2, 3)
    assert scale == pytest.approx((3, 3, 3))
    assert rotation_angle_degrees(rotation) == pytest.approx(90)


@pytest.mark.skipif(has_pxr(), reason="only meaningful without usd-core")
def test_missing_usd_core_is_clear_adapter_error() -> None:
    with pytest.raises(AdapterError, match="usd-core"):
        load_usd(USD / "valid" / "prp_crate.usda")


@pytest.mark.usd
@needs_usd
def test_valid_usda_normalizes() -> None:
    scene = load_usd(USD / "valid" / "prp_crate.usda", "prp_crate.usda")
    assert scene.up_axis == "Y" and scene.meters_per_unit == 1.0
    paths = [n.path for n in scene.nodes]
    assert paths == ["/PRP_Crate_GRP", "/PRP_Crate_GRP/PRP_Crate_GEO"]
    assert scene.triangle_count == 12
    assert scene.nodes[0].translation == pytest.approx((0, 0.5, 0))


@pytest.mark.usd
@needs_usd
def test_unauthored_metadata_is_none() -> None:
    scene = load_usd(USD / "invalid" / "missing_stage_metadata.usda")
    assert scene.up_axis is None and scene.meters_per_unit is None


@pytest.mark.usd
@needs_usd
def test_zup_centimeters_and_transform() -> None:
    scene = load_usd(USD / "invalid" / "zup_centimeters.usda")
    assert scene.up_axis == "Z" and scene.meters_per_unit == pytest.approx(0.01)
    group = scene.nodes[0]
    assert group.scale == pytest.approx((100, 100, 100))
    assert rotation_angle_degrees(group.rotation) == pytest.approx(90)


@pytest.mark.usd
@needs_usd
def test_usd_fixture_exit_codes(tmp_path: Path) -> None:
    from core.cli import main

    assert main(["validate", str(USD / "valid")]) == 0
    assert main(["validate", str(USD / "invalid")]) == 1
