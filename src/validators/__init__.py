"""DCC-independent QC validators.

Importing this package registers every built-in validator with ``default_registry``.
Modules here depend only on ``core`` and the standard library; they never import
``bpy``, ``maya`` or ``hou``.
"""

from validators import (  # noqa: F401 - imported for registration side effects
    coordinate_system,
    geometry,
    naming,
    paths,
    transforms,
    triangle_count,
)
from validators.base import BaseValidator
from validators.registry import ValidatorRegistry, default_registry, register
from validators.report import QCReport, QCResult, Severity

__all__ = [
    "BaseValidator",
    "QCReport",
    "QCResult",
    "Severity",
    "ValidatorRegistry",
    "default_registry",
    "register",
]
