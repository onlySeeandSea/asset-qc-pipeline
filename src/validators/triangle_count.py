"""TRI_BUDGET: the asset (one prop) stays within the triangle budget."""

from __future__ import annotations

from core.scene import Scene
from validators.base import BaseValidator
from validators.registry import register
from validators.report import QCResult

TOP_MESHES = 5


@register
class TriangleBudgetValidator(BaseValidator):
    rule_id = "TRI_BUDGET"
    description = "Triangulated count per prop is at most 50,000."

    def validate(self, scene: Scene) -> list[QCResult]:
        budget = self.config.triangle_budget
        total = scene.triangle_count
        if total <= budget:
            return []
        per_mesh = sorted(
            ((n.path, n.mesh.triangle_count) for n in scene.nodes if n.mesh is not None),
            key=lambda item: item[1],
            reverse=True,
        )
        return [
            self.result(
                scene,
                f"Asset has {total:,} triangles; the budget is {budget:,} per prop.",
                details={
                    "triangles": total,
                    "budget": budget,
                    "largest_meshes": [
                        {"node": p, "triangles": t} for p, t in per_mesh[:TOP_MESHES]
                    ],
                },
            )
        ]
