"""NODE_NAMING: node names follow the strict, case-sensitive naming convention."""

from __future__ import annotations

import re

from core.scene import Scene
from validators.base import BaseValidator
from validators.registry import register
from validators.report import QCResult


@register
class NamingValidator(BaseValidator):
    rule_id = "NODE_NAMING"
    description = "Node names match ^[A-Z]{2,4}_[a-zA-Z0-9]+_(GEO|GRP|JNT|CTRL)$ (case-sensitive)."

    def validate(self, scene: Scene) -> list[QCResult]:
        # fullmatch, not match: '$' alone would also accept a trailing newline.
        pattern = re.compile(self.config.naming_pattern)
        results: list[QCResult] = []
        for node in scene.nodes:
            if node.kind not in self.config.naming_kinds:
                continue
            if pattern.fullmatch(node.name):
                continue
            shown = node.name or "<unnamed>"
            results.append(
                self.result(
                    scene,
                    f"Object name '{shown}' does not match the required naming convention "
                    f"{self.config.naming_pattern}.",
                    node=node.path,
                    details={"name": node.name, "kind": node.kind.value},
                )
            )
        return results
