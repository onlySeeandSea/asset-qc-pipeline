"""COORD_UP_AXIS and UNIT_SCALE: Y-up, one unit equals one meter, both stated explicitly."""

from __future__ import annotations

from core.scene import Scene
from validators.base import BaseValidator
from validators.registry import register
from validators.report import QCResult


@register
class UpAxisValidator(BaseValidator):
    rule_id = "COORD_UP_AXIS"
    description = "The asset identifies Y as its up axis."

    def validate(self, scene: Scene) -> list[QCResult]:
        required = self.config.required_up_axis.upper()
        if scene.up_axis is None:
            return [
                self.result(
                    scene,
                    f"Up axis is not identified; the asset must state {required}-up explicitly.",
                    details={"found": None, "required": required},
                )
            ]
        found = scene.up_axis.upper()
        if found != required:
            return [
                self.result(
                    scene,
                    f"Up axis is {found}; assets must be {required}-up.",
                    details={"found": found, "required": required},
                )
            ]
        return []


@register
class UnitScaleValidator(BaseValidator):
    rule_id = "UNIT_SCALE"
    description = "One unit equals one meter, and the unit scale is explicit."

    def validate(self, scene: Scene) -> list[QCResult]:
        required = self.config.meters_per_unit
        found = scene.meters_per_unit
        if found is None:
            return [
                self.result(
                    scene,
                    "Unit scale is not stated; unit conversion must be explicit "
                    f"(required: {required:g} meters per unit).",
                    details={"found": None, "required": required},
                )
            ]
        if abs(found - required) > self.config.unit_tolerance:
            return [
                self.result(
                    scene,
                    f"One unit equals {found:g} m; one unit must equal {required:g} m.",
                    details={"found": found, "required": required},
                )
            ]
        return []
