"""Validation thresholds. Defaults must match the table in ``docs/requirements.md``."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from core.scene import NodeKind

DEFAULT_NAMING_PATTERN = r"^[A-Z]{2,4}_[a-zA-Z0-9]+_(GEO|GRP|JNT|CTRL)$"
DEFAULT_TRIANGLE_BUDGET = 50_000


class MeshPolicy(StrEnum):
    CLOSED = "closed"  # boundary edges are errors (watertight props)
    OPEN = "open"  # boundary edges allowed (cards, planes, foliage)


@dataclass(frozen=True, slots=True)
class ValidationConfig:
    required_up_axis: str = "Y"
    meters_per_unit: float = 1.0
    unit_tolerance: float = 1e-6
    transform_tolerance: float = 1e-4
    frozen_transform_kinds: frozenset[NodeKind] = field(
        default_factory=lambda: frozenset({NodeKind.MESH, NodeKind.GROUP, NodeKind.CONTROL})
    )
    naming_pattern: str = DEFAULT_NAMING_PATTERN
    naming_kinds: frozenset[NodeKind] = field(
        default_factory=lambda: frozenset(
            {NodeKind.MESH, NodeKind.GROUP, NodeKind.JOINT, NodeKind.CONTROL}
        )
    )
    mesh_policy: MeshPolicy = MeshPolicy.CLOSED
    weld_tolerance: float = 1e-6
    triangle_budget: int = DEFAULT_TRIANGLE_BUDGET
