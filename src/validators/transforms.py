"""XFORM_FROZEN: applicable nodes have identity rotation and unit scale."""

from __future__ import annotations

from core.mathutil import is_identity_rotation, is_unit_scale, rotation_angle_degrees
from core.scene import Scene
from validators.base import BaseValidator
from validators.registry import register
from validators.report import QCResult


def _fmt(values: tuple[float, ...]) -> str:
    return "(" + ", ".join(f"{v:.4g}" for v in values) + ")"


@register
class FrozenTransformValidator(BaseValidator):
    rule_id = "XFORM_FROZEN"
    description = "Mesh, group and control nodes have rotation (0, 0, 0) and scale (1, 1, 1)."

    def validate(self, scene: Scene) -> list[QCResult]:
        tol = self.config.transform_tolerance
        results: list[QCResult] = []
        for node in scene.nodes:
            if node.kind not in self.config.frozen_transform_kinds:
                continue
            rotated = not is_identity_rotation(node.rotation, tol)
            scaled = not is_unit_scale(node.scale, tol)
            if not (rotated or scaled):
                continue
            problems = []
            if rotated:
                problems.append(f"rotation of {rotation_angle_degrees(node.rotation):.4g} deg")
            if scaled:
                problems.append(f"scale {_fmt(node.scale)}")
            results.append(
                self.result(
                    scene,
                    f"Transform is not frozen on '{node.name or node.path}': "
                    f"{' and '.join(problems)}; expected rotation (0, 0, 0) and scale (1, 1, 1).",
                    node=node.path,
                    details={
                        "rotation_quat_wxyz": list(node.rotation),
                        "scale": list(node.scale),
                    },
                )
            )
        return results
