"""The common validator interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar

from core.config import ValidationConfig
from core.scene import Scene
from validators.report import QCResult, Severity


class BaseValidator(ABC):
    """Base class for every QC rule.

    Subclasses set a unique ``rule_id``, implement :meth:`validate` against the
    normalized :class:`core.scene.Scene`, and return one :class:`QCResult` per violation
    (an empty list means the check passed). Validators never touch DCC objects.
    """

    rule_id: ClassVar[str]
    description: ClassVar[str] = ""

    def __init__(self, config: ValidationConfig | None = None) -> None:
        self.config = config or ValidationConfig()

    @abstractmethod
    def validate(self, scene: Scene) -> list[QCResult]:
        """Return the violations found in ``scene``."""

    def result(
        self,
        scene: Scene,
        message: str,
        *,
        severity: Severity = Severity.ERROR,
        node: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> QCResult:
        return QCResult(
            asset_path=scene.asset_path,
            rule_id=self.rule_id,
            severity=severity,
            message=message,
            node=node,
            details=details,
        )
