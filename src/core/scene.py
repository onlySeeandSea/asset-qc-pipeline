"""Normalized, DCC-independent scene representation.

Every adapter (glTF, OpenUSD, Blender) converts its source into these
plain, immutable dataclasses. Validators only ever see this model.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum

from core.mathutil import IDENTITY_QUAT, UNIT_SCALE, ZERO_VEC, Quat, Vec3


class NodeKind(StrEnum):
    MESH = "mesh"
    GROUP = "group"
    JOINT = "joint"
    CONTROL = "control"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Mesh:
    """Polygon mesh in local space: positions plus faces as vertex-index tuples."""

    points: tuple[Vec3, ...]
    faces: tuple[tuple[int, ...], ...]

    @property
    def triangle_count(self) -> int:
        """Triangles after fan triangulation: an n-gon counts as ``n - 2``."""
        return sum(max(len(face) - 2, 0) for face in self.faces)


@dataclass(frozen=True, slots=True)
class SceneNode:
    """One node (object, transform, prim, joint) of a scene.

    ``path`` is a scene path with ``/`` separators (``/PRP_Crate_GRP/PRP_Crate_GEO``).
    ``rotation`` is a ``(w, x, y, z)`` quaternion of the node's local transform.
    """

    path: str
    name: str
    kind: NodeKind
    translation: Vec3 = ZERO_VEC
    rotation: Quat = IDENTITY_QUAT
    scale: Vec3 = UNIT_SCALE
    mesh: Mesh | None = None


@dataclass(frozen=True, slots=True)
class Scene:
    """A normalized asset or DCC scene.

    ``up_axis`` and ``meters_per_unit`` are ``None`` when the source does not state them
    explicitly. Adapters must never fill in a guessed default.
    """

    asset_path: str
    source_format: str
    up_axis: str | None
    meters_per_unit: float | None
    nodes: tuple[SceneNode, ...] = ()
    external_references: tuple[str, ...] = ()
    metadata: dict[str, str] = field(default_factory=dict)

    def mesh_nodes(self) -> Iterator[SceneNode]:
        return (node for node in self.nodes if node.mesh is not None)

    @property
    def triangle_count(self) -> int:
        return sum(node.mesh.triangle_count for node in self.nodes if node.mesh is not None)


def join_path(parent: str, name: str) -> str:
    """Join a parent scene path and a child name (``""`` is the root)."""
    parent = parent.rstrip("/")
    return f"{parent}/{name}"
