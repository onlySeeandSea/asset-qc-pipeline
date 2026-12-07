"""GEOM_MANIFOLD: meshes are manifold under the selected mesh policy.

Vertices with coincident positions are welded first, because glTF and most exporters
split vertices along UV and normal seams; without welding every seam would look like an
open boundary.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from core.config import MeshPolicy
from core.mathutil import Vec3
from core.scene import Mesh, Scene
from validators.base import BaseValidator
from validators.registry import register
from validators.report import QCResult, Severity

Edge = tuple[int, int]
SAMPLE_LIMIT = 5


@dataclass(slots=True)
class MeshTopology:
    invalid_faces: list[int] = field(default_factory=list)
    non_manifold_edges: list[Edge] = field(default_factory=list)
    boundary_edges: list[Edge] = field(default_factory=list)
    inconsistent_edges: list[Edge] = field(default_factory=list)


def weld_points(points: tuple[Vec3, ...], tolerance: float) -> list[int]:
    """Map each point index to the index of the first point at the same grid position."""
    grid = tolerance if tolerance > 0 else 1e-12
    first: dict[tuple[int, int, int], int] = {}
    remap: list[int] = []
    for index, (x, y, z) in enumerate(points):
        key = (round(x / grid), round(y / grid), round(z / grid))
        remap.append(first.setdefault(key, index))
    return remap


def _clean_face(face: tuple[int, ...], remap: list[int]) -> list[int]:
    welded = [remap[i] for i in face]
    cleaned = [v for i, v in enumerate(welded) if v != welded[i - 1]] if len(welded) > 1 else []
    return cleaned


def analyze_mesh(mesh: Mesh, weld_tolerance: float) -> MeshTopology:
    topo = MeshTopology()
    remap = weld_points(mesh.points, weld_tolerance)
    count = len(mesh.points)
    undirected: Counter[Edge] = Counter()
    directed: Counter[Edge] = Counter()

    for face_index, face in enumerate(mesh.faces):
        if any(i < 0 or i >= count for i in face):
            topo.invalid_faces.append(face_index)
            continue
        loop = _clean_face(face, remap)
        if len(set(loop)) < 3:
            topo.invalid_faces.append(face_index)
            continue
        for i, a in enumerate(loop):
            b = loop[(i + 1) % len(loop)]
            undirected[(min(a, b), max(a, b))] += 1
            directed[(a, b)] += 1

    for edge, faces in undirected.items():
        if faces > 2:
            topo.non_manifold_edges.append(edge)
        elif faces == 1:
            topo.boundary_edges.append(edge)
        else:
            a, b = edge
            if directed[(a, b)] == 2 or directed[(b, a)] == 2:
                topo.inconsistent_edges.append(edge)
    return topo


@register
class ManifoldGeometryValidator(BaseValidator):
    rule_id = "GEOM_MANIFOLD"
    description = (
        "Meshes are manifold: no non-manifold edges, invalid faces or (closed policy) holes."
    )

    def validate(self, scene: Scene) -> list[QCResult]:
        policy = self.config.mesh_policy
        results: list[QCResult] = []
        for node in scene.mesh_nodes():
            assert node.mesh is not None  # guaranteed by mesh_nodes()
            topo = analyze_mesh(node.mesh, self.config.weld_tolerance)
            label = node.name or node.path
            checks: list[tuple[bool, list[int] | list[Edge], Severity, str]] = [
                (
                    True,
                    topo.invalid_faces,
                    Severity.ERROR,
                    "invalid face(s) (fewer than 3 distinct vertices or out-of-range indices)",
                ),
                (
                    True,
                    topo.non_manifold_edges,
                    Severity.ERROR,
                    "non-manifold edge(s) shared by more than two faces",
                ),
                (
                    policy is MeshPolicy.CLOSED,
                    topo.boundary_edges,
                    Severity.ERROR,
                    "boundary edge(s); the 'closed' mesh policy requires watertight geometry",
                ),
                (
                    True,
                    topo.inconsistent_edges,
                    Severity.WARNING,
                    "edge(s) with inconsistent face winding",
                ),
            ]
            for enabled, items, severity, problem in checks:
                if not (enabled and items):
                    continue
                samples = [list(i) if isinstance(i, tuple) else i for i in items[:SAMPLE_LIMIT]]
                results.append(
                    self.result(
                        scene,
                        f"Mesh '{label}' has {len(items)} {problem}.",
                        severity=severity,
                        node=node.path,
                        details={
                            "count": len(items),
                            "samples": samples,
                            "mesh_policy": policy.value,
                        },
                    )
                )
        return results
