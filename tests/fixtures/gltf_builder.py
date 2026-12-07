"""Procedural geometry and a minimal glTF 2.0 writer for lightweight test fixtures.

Standard library only. Produces ``.gltf`` files with embedded base64 buffers or
``.glb`` files, typically a few kilobytes each.
"""

from __future__ import annotations

import base64
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Point = tuple[float, float, float]
Face = tuple[int, ...]

FLOAT, UINT32 = 5126, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963

CUBE_POINTS: tuple[Point, ...] = (
    (-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (-0.5, 0.5, -0.5),
    (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5),
)  # fmt: skip
# Quads wound counter-clockwise seen from outside (consistent orientation).
CUBE_QUADS: tuple[Face, ...] = (
    (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5),
)  # fmt: skip


def triangulate(faces: tuple[Face, ...]) -> tuple[Face, ...]:
    return tuple((f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1))


def cube() -> tuple[tuple[Point, ...], tuple[Face, ...]]:
    """Closed, consistently wound cube: 8 points, 12 triangles."""
    return CUBE_POINTS, triangulate(CUBE_QUADS)


def split_cube() -> tuple[tuple[Point, ...], tuple[Face, ...]]:
    """Cube with 4 unshared points per side, like a glTF export split at UV seams."""
    points: list[Point] = []
    quads: list[Face] = []
    for quad in CUBE_QUADS:
        start = len(points)
        points.extend(CUBE_POINTS[i] for i in quad)
        quads.append((start, start + 1, start + 2, start + 3))
    return tuple(points), triangulate(tuple(quads))


def open_box() -> tuple[tuple[Point, ...], tuple[Face, ...]]:
    """Cube without its top side: 4 boundary edges."""
    return CUBE_POINTS, triangulate(tuple(q for q in CUBE_QUADS if q != (3, 7, 6, 2)))


def finned_cube() -> tuple[tuple[Point, ...], tuple[Face, ...]]:
    """Cube plus an extra triangle on edge 0-1, making that edge non-manifold."""
    points, faces = cube()
    return (*points, (0.0, -1.5, -0.5)), (*faces, (0, 1, 8))


def grid(cells: int) -> tuple[tuple[Point, ...], tuple[Face, ...]]:
    """Flat ``cells x cells`` grid: ``2 * cells**2`` triangles (open boundary)."""
    n = cells + 1
    points = tuple((x / cells, 0.0, z / cells) for z in range(n) for x in range(n))
    faces: list[Face] = []
    for z in range(cells):
        for x in range(cells):
            a = z * n + x
            faces += [(a, a + n, a + 1), (a + 1, a + n, a + n + 1)]
    return points, tuple(faces)


@dataclass
class GltfBuilder:
    """Accumulates meshes and nodes, then writes ``.gltf`` (embedded) or ``.glb``."""

    generator: str = "asset-qc-pipeline fixture generator"
    _data: bytearray = field(default_factory=bytearray)
    _doc: dict[str, Any] = field(
        default_factory=lambda: {
            "accessors": [],
            "bufferViews": [],
            "meshes": [],
            "nodes": [],
        }
    )

    def _view(self, payload: bytes, target: int) -> int:
        while len(self._data) % 4:
            self._data.append(0)
        self._doc["bufferViews"].append(
            {
                "buffer": 0,
                "byteOffset": len(self._data),
                "byteLength": len(payload),
                "target": target,
            }
        )
        self._data.extend(payload)
        return len(self._doc["bufferViews"]) - 1

    def add_mesh(self, name: str, points: tuple[Point, ...], triangles: tuple[Face, ...]) -> int:
        flat_points = [c for p in points for c in p]
        flat_indices = [i for t in triangles for i in t]
        pos_view = self._view(struct.pack(f"<{len(flat_points)}f", *flat_points), ARRAY_BUFFER)
        idx_view = self._view(
            struct.pack(f"<{len(flat_indices)}I", *flat_indices), ELEMENT_ARRAY_BUFFER
        )
        accessors = self._doc["accessors"]
        accessors.append(
            {
                "bufferView": pos_view,
                "componentType": FLOAT,
                "count": len(points),
                "type": "VEC3",
                "min": [min(p[i] for p in points) for i in range(3)],
                "max": [max(p[i] for p in points) for i in range(3)],
            }
        )
        accessors.append(
            {
                "bufferView": idx_view,
                "componentType": UINT32,
                "count": len(flat_indices),
                "type": "SCALAR",
            }
        )
        self._doc["meshes"].append(
            {
                "name": name,
                "primitives": [
                    {"attributes": {"POSITION": len(accessors) - 2}, "indices": len(accessors) - 1}
                ],
            }
        )
        return len(self._doc["meshes"]) - 1

    def add_node(self, name: str | None, **props: Any) -> int:
        node: dict[str, Any] = {} if name is None else {"name": name}
        node.update(props)
        self._doc["nodes"].append(node)
        return len(self._doc["nodes"]) - 1

    def add_image(self, uri: str) -> None:
        self._doc.setdefault("images", []).append({"uri": uri})

    def document(self, roots: list[int], *, embed: bool = True) -> dict[str, Any]:
        doc = {"asset": {"version": "2.0", "generator": self.generator}, **self._doc}
        doc["scenes"] = [{"nodes": roots}]
        doc["scene"] = 0
        buffer: dict[str, Any] = {"byteLength": len(self._data)}
        if embed:
            encoded = base64.b64encode(bytes(self._data)).decode("ascii")
            buffer["uri"] = f"data:application/octet-stream;base64,{encoded}"
        doc["buffers"] = [buffer]
        return doc

    def write_gltf(self, path: Path, roots: list[int]) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, not write_text: always LF, so fixtures are identical on Windows and Linux.
        path.write_bytes((json.dumps(self.document(roots), indent=1) + "\n").encode("utf-8"))
        return path

    def write_glb(self, path: Path, roots: list[int]) -> Path:
        json_chunk = json.dumps(self.document(roots, embed=False)).encode("utf-8")
        json_chunk += b" " * (-len(json_chunk) % 4)
        bin_chunk = bytes(self._data) + b"\x00" * (-len(self._data) % 4)
        total = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
        blob = struct.pack("<4sII", b"glTF", 2, total)
        blob += struct.pack("<II", len(json_chunk), 0x4E4F534A) + json_chunk
        blob += struct.pack("<II", len(bin_chunk), 0x004E4942) + bin_chunk
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
        return path


def prop_asset(
    prefix: str = "PRP",
    base: str = "Crate",
    *,
    geometry: tuple[tuple[Point, ...], tuple[Face, ...]] | None = None,
    group_props: dict[str, Any] | None = None,
    mesh_props: dict[str, Any] | None = None,
    group_name: str | None = None,
    mesh_name: str | None = None,
) -> tuple[GltfBuilder, list[int]]:
    """A ``<PFX>_<Base>_GRP`` group holding one ``<PFX>_<Base>_GEO`` mesh node."""
    builder = GltfBuilder()
    points, triangles = geometry or split_cube()
    mesh = builder.add_mesh(f"{base}_mesh", points, triangles)
    geo = builder.add_node(
        mesh_name if mesh_name is not None else f"{prefix}_{base}_GEO",
        mesh=mesh,
        **(mesh_props or {}),
    )
    grp = builder.add_node(
        group_name if group_name is not None else f"{prefix}_{base}_GRP",
        children=[geo],
        **(group_props or {}),
    )
    return builder, [grp]
