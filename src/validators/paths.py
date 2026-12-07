"""PATH_PORTABILITY: external references are relative paths or resolver identifiers."""

from __future__ import annotations

from core.paths import is_portable_reference
from core.scene import Scene
from validators.base import BaseValidator
from validators.registry import register
from validators.report import QCResult


@register
class PortablePathValidator(BaseValidator):
    rule_id = "PATH_PORTABILITY"
    description = "No absolute, drive-letter or UNC paths in external references."

    def validate(self, scene: Scene) -> list[QCResult]:
        return [
            self.result(
                scene,
                f"External reference '{ref}' is machine-specific; use a relative path or an "
                "asset resolver identifier.",
                details={"reference": ref},
            )
            for ref in dict.fromkeys(scene.external_references)
            if not is_portable_reference(ref)
        ]
