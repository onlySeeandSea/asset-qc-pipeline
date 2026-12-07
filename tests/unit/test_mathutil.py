import math

import pytest

from core.mathutil import (
    decompose_basis,
    euler_degrees_to_quat,
    is_identity_rotation,
    normalize_quat,
    quat_from_axis_angle,
    rotate_vector,
    rotation_angle_degrees,
)


def approx_vec(v):
    return pytest.approx(v, abs=1e-9)


def test_euler_single_axis() -> None:
    q = euler_degrees_to_quat((0, 90, 0))
    assert rotate_vector(q, (1, 0, 0)) == approx_vec((0, 0, -1))


def test_euler_order_xyz_applies_x_first() -> None:
    q = euler_degrees_to_quat((90, 90, 0), "xyz")
    # X90 maps +Y to +Z, then Y90 maps +Z to +X.
    assert rotate_vector(q, (0, 1, 0)) == approx_vec((1, 0, 0))


def test_euler_order_matters() -> None:
    assert euler_degrees_to_quat((90, 90, 0), "xyz") != pytest.approx(
        euler_degrees_to_quat((90, 90, 0), "yxz")
    )


def test_invalid_order() -> None:
    with pytest.raises(ValueError):
        euler_degrees_to_quat((0, 0, 0), "xxy")


def test_normalize_makes_w_positive() -> None:
    assert normalize_quat((-2.0, 0.0, 0.0, 0.0)) == (1.0, 0.0, 0.0, 0.0)


@pytest.mark.parametrize("angle", [0, 15, 90, 179])
def test_decompose_round_trip(angle: float) -> None:
    q = quat_from_axis_angle((1, 2, 3), angle)
    s = (2.0, 3.0, 0.5)
    axes = [rotate_vector(q, a) for a in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    scaled = [tuple(c * s[i] for c in axes[i]) for i in range(3)]
    rotation, scale = decompose_basis(*scaled)  # type: ignore[arg-type]
    assert scale == pytest.approx(s)
    assert rotation_angle_degrees(rotation) == pytest.approx(angle, abs=1e-6)


def test_decompose_mirrored_basis_gives_negative_scale() -> None:
    _, scale = decompose_basis((-1, 0, 0), (0, 1, 0), (0, 0, 1))
    assert scale == (-1, 1, 1)


def test_identity_checks() -> None:
    assert is_identity_rotation((1, 0, 0, 0), 1e-4)
    assert not is_identity_rotation(quat_from_axis_angle((0, 1, 0), 1), 1e-4)
    assert rotation_angle_degrees((math.cos(math.pi / 4), 0, math.sin(math.pi / 4), 0)) == (
        pytest.approx(90)
    )
