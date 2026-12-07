import pytest

from tests.helpers import scene
from validators.coordinate_system import UnitScaleValidator, UpAxisValidator


def test_y_up_passes() -> None:
    assert UpAxisValidator().validate(scene(up_axis="Y")) == []


def test_lowercase_y_is_accepted() -> None:
    assert UpAxisValidator().validate(scene(up_axis="y")) == []


def test_z_up_fails() -> None:
    (result,) = UpAxisValidator().validate(scene(up_axis="Z"))
    assert result.rule_id == "COORD_UP_AXIS"
    assert result.details == {"found": "Z", "required": "Y"}


def test_unidentified_up_axis_fails() -> None:
    (result,) = UpAxisValidator().validate(scene(up_axis=None))
    assert "not identified" in result.message


def test_meters_pass() -> None:
    assert UnitScaleValidator().validate(scene(meters_per_unit=1.0)) == []


@pytest.mark.parametrize("value", [0.01, 0.001, 0.3048, 100.0, 1.00001])
def test_other_units_fail(value: float) -> None:
    (result,) = UnitScaleValidator().validate(scene(meters_per_unit=value))
    assert result.rule_id == "UNIT_SCALE"
    assert result.details is not None and result.details["found"] == value


def test_within_tolerance_passes() -> None:
    assert UnitScaleValidator().validate(scene(meters_per_unit=1.0 + 5e-7)) == []


def test_implicit_units_fail() -> None:
    (result,) = UnitScaleValidator().validate(scene(meters_per_unit=None))
    assert "explicit" in result.message
