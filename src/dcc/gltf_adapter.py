"""glTF 2.0 adapter (``.gltf`` and ``.glb``), standard library only.

glTF fixes Y-up and meters in its specification, so every glTF scene identifies both
explicitly. Geometry is read from ``POSITION`` and ``indices`` accessors; node
transforms come from ``matrix`` or ``translation``/``rotation``/``scale``.
"""

from __future__ import annotations

import base64
import json
import logging
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from core.errors import AdapterError
from core.mathutil import Quat, Vec3, decompose_basis, normalize_quat
from core.scene import Mesh, NodeKind, Scene, SceneNode, join_path

log = logging.getLogger(__name__)

GLB_MAGIC = b"glTF"
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942
COMPONENT_FORMATS = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
TYPE_SIZES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
MODE_TRIANGLES, MODE_STRIP, MODE_FAN = 4, 5, 6

JsonDict = dict[str, Any]


def read_document(path: Path) -> tuple[JsonDict, bytes | None]:
    """Return the glTF JSON document and the GLB binary chunk (if any)."""
    raw = path.read_bytes()
    if raw[:4] == GLB_MAGIC:
        return _parse_glb(raw)
    try:
        document = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AdapterError(f"Invalid glTF JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise AdapterError("Invalid glTF: top-level JSON value is not an object")
    return document, None


def _parse_glb(raw: bytes) -> tuple[JsonDict, bytes | None]:
    if len(raw) < 12:
        raise AdapterError("Invalid GLB: file is shorter than its 12-byte header")
    _magic, version, length = struct.unpack_from("<4sII", raw, 0)
    if version != 2:
        raise AdapterError(f"Unsupported GLB container version {version}")
    if length > len(raw):
        raise AdapterError("Invalid GLB: header length exceeds file size")
    offset, document, binary = 12, None, None
    while offset + 8 <= length:
        chunk_length, chunk_type = struct.unpack_from("<II", raw, offset)
        start, end = offset + 8, offset + 8 + chunk_length
        if end > length:
            raise AdapterError("Invalid GLB: chunk extends past end of file")
        if chunk_type == CHUNK_JSON and document is None:
            try:
                document = json.loads(raw[start:end].decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise AdapterError(f"Invalid GLB JSON chunk: {exc}") from exc
        elif chunk_type == CHUNK_BIN and binary is None:
            binary = raw[start:end]
        offset = end
    if not isinstance(document, dict):
        raise AdapterError("Invalid GLB: missing JSON chunk")
    return document, binary


class _Buffers:
    """Loads buffers lazily: GLB binary chunk, base64 data URIs or relative files."""

    def __init__(self, document: JsonDict, base_dir: Path, glb_bin: bytes | None) -> None:
        self._specs: list[JsonDict] = document.get("buffers", [])
        self._base_dir = base_dir
        self._glb_bin = glb_bin
        self._cache: dict[int, bytes] = {}

    def get(self, index: int) -> bytes:
        if index not in self._cache:
            self._cache[index] = self._load(index)
        return self._cache[index]

    def _load(self, index: int) -> bytes:
        spec = self._specs[index]
        uri = spec.get("uri")
        if uri is None:
            if self._glb_bin is None:
                raise AdapterError(f"Buffer {index} has no uri and there is no GLB binary chunk")
            return self._glb_bin
        if uri.startswith("data:"):
            header, _, payload = uri.partition(",")
            if not header.endswith(";base64"):
                raise AdapterError(f"Buffer {index}: only base64 data URIs are supported")
            return base64.b64decode(payload)
        target = Path(unquote(uri))
        if not target.is_absolute():
            target = self._base_dir / target
        try:
            return target.read_bytes()
        except OSError as exc:
            raise AdapterError(f"Buffer {index}: cannot read '{uri}': {exc.strerror}") from exc


def read_accessor(document: JsonDict, buffers: _Buffers, index: int) -> list[tuple[float, ...]]:
    """Read an accessor into a list of tuples (one tuple per element)."""
    accessor = document["accessors"][index]
    if "sparse" in accessor:
        raise AdapterError(f"Accessor {index}: sparse accessors are not supported")
    count = int(accessor["count"])
    width = TYPE_SIZES[accessor["type"]]
    fmt = COMPONENT_FORMATS[accessor["componentType"]]
    if "bufferView" not in accessor:
        return [(0.0,) * width] * count  # spec: an accessor without a view is all zeros
    view = document["bufferViews"][accessor["bufferView"]]
    data = buffers.get(view["buffer"])
    element = struct.calcsize(f"<{width}{fmt}")
    stride = view.get("byteStride") or element
    start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    view_end = view.get("byteOffset", 0) + view["byteLength"]
    end = start + stride * (count - 1) + element if count else start
    if end > view_end or view_end > len(data):
        raise AdapterError(f"Accessor {index} reads past the end of its buffer view")
    if stride == element:
        flat = struct.unpack_from(f"<{count * width}{fmt}", data, start)
        return [tuple(flat[i : i + width]) for i in range(0, len(flat), width)]
    return [struct.unpack_from(f"<{width}{fmt}", data, start + i * stride) for i in range(count)]


def faces_for_primitive(mode: int, indices: list[int]) -> list[tuple[int, ...]]:
    """Triangles of a primitive. Points and lines (modes 0-3) have no faces."""
    if mode == MODE_TRIANGLES:
        return [tuple(indices[i : i + 3]) for i in range(0, len(indices) - 2, 3)]
    if mode == MODE_STRIP:
        return [
            (indices[i], indices[i + 1], indices[i + 2])
            if i % 2 == 0
            else (indices[i + 1], indices[i], indices[i + 2])
            for i in range(len(indices) - 2)
        ]
    if mode == MODE_FAN:
        return [(indices[0], indices[i + 1], indices[i + 2]) for i in range(len(indices) - 2)]
    return []


def read_mesh(document: JsonDict, buffers: _Buffers, mesh_index: int) -> Mesh:
    points: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    for primitive in document["meshes"][mesh_index].get("primitives", []):
        position = primitive.get("attributes", {}).get("POSITION")
        if position is None:
            continue
        prim_points = read_accessor(document, buffers, position)
        if "indices" in primitive:
            indices = [int(v[0]) for v in read_accessor(document, buffers, primitive["indices"])]
        else:
            indices = list(range(len(prim_points)))
        offset = len(points)
        points.extend((float(p[0]), float(p[1]), float(p[2])) for p in prim_points)
        for face in faces_for_primitive(primitive.get("mode", MODE_TRIANGLES), indices):
            faces.append(tuple(i + offset for i in face))
    return Mesh(points=tuple(points), faces=tuple(faces))


def node_transform(node: JsonDict) -> tuple[Vec3, Quat, Vec3]:
    """``(translation, rotation_wxyz, scale)`` from a glTF node."""
    if "matrix" in node:
        m = [float(v) for v in node["matrix"]]  # column-major 4x4
        rotation, scale = decompose_basis(
            (m[0], m[1], m[2]), (m[4], m[5], m[6]), (m[8], m[9], m[10])
        )
        return (m[12], m[13], m[14]), rotation, scale
    t = [float(v) for v in node.get("translation", [0.0, 0.0, 0.0])]
    x, y, z, w = (float(v) for v in node.get("rotation", [0.0, 0.0, 0.0, 1.0]))
    s = [float(v) for v in node.get("scale", [1.0, 1.0, 1.0])]
    return (t[0], t[1], t[2]), normalize_quat((w, x, y, z)), (s[0], s[1], s[2])


def _root_nodes(document: JsonDict) -> list[int]:
    scenes = document.get("scenes")
    if scenes:
        return list(scenes[document.get("scene", 0)].get("nodes", []))
    children = {c for n in document.get("nodes", []) for c in n.get("children", [])}
    return [i for i in range(len(document.get("nodes", []))) if i not in children]


def _walk(document: JsonDict, roots: list[int]) -> Iterator[tuple[int, str]]:
    nodes = document.get("nodes", [])
    stack = [(index, "") for index in reversed(roots)]
    visiting: set[int] = set()
    while stack:
        index, parent = stack.pop()
        if index in visiting:
            raise AdapterError(f"Node {index} appears twice in the hierarchy (cycle or reuse)")
        visiting.add(index)
        node = nodes[index]
        path = join_path(parent, node.get("name") or f"node_{index}")
        yield index, path
        stack.extend((child, path) for child in reversed(node.get("children", [])))


def _external_references(document: JsonDict) -> tuple[str, ...]:
    refs = [
        item["uri"]
        for key in ("buffers", "images")
        for item in document.get(key, [])
        if isinstance(item.get("uri"), str) and not item["uri"].startswith("data:")
    ]
    return tuple(refs)


def load_gltf(path: Path, asset_path: str | None = None) -> Scene:
    """Load a ``.gltf`` or ``.glb`` file into a normalized :class:`Scene`."""
    asset_path = asset_path or path.as_posix()
    try:
        document, glb_bin = read_document(path)
        version = str(document.get("asset", {}).get("version", ""))
        if not version.startswith("2"):
            raise AdapterError(f"Unsupported glTF version '{version or 'missing'}' (need 2.x)")
        buffers = _Buffers(document, path.parent, glb_bin)
        joints = {j for skin in document.get("skins", []) for j in skin.get("joints", [])}
        mesh_cache: dict[int, Mesh] = {}
        scene_nodes: list[SceneNode] = []
        for index, node_path in _walk(document, _root_nodes(document)):
            node = document["nodes"][index]
            translation, rotation, scale = node_transform(node)
            mesh = None
            if "mesh" in node:
                mesh_index = int(node["mesh"])
                if mesh_index not in mesh_cache:
                    mesh_cache[mesh_index] = read_mesh(document, buffers, mesh_index)
                mesh = mesh_cache[mesh_index]
                kind = NodeKind.MESH
            elif index in joints:
                kind = NodeKind.JOINT
            elif "camera" in node or "KHR_lights_punctual" in node.get("extensions", {}):
                kind = NodeKind.OTHER
            else:
                kind = NodeKind.GROUP
            scene_nodes.append(
                SceneNode(
                    path=node_path,
                    name=node.get("name", ""),
                    kind=kind,
                    translation=translation,
                    rotation=rotation,
                    scale=scale,
                    mesh=mesh,
                )
            )
    except AdapterError:
        raise
    except (KeyError, IndexError, TypeError, ValueError, struct.error) as exc:
        raise AdapterError(f"Malformed glTF ({type(exc).__name__}: {exc})") from exc

    return Scene(
        asset_path=asset_path,
        source_format="glb" if glb_bin is not None or path.suffix.lower() == ".glb" else "gltf",
        up_axis="Y",  # fixed by the glTF 2.0 specification
        meters_per_unit=1.0,  # fixed by the glTF 2.0 specification
        nodes=tuple(scene_nodes),
        external_references=_external_references(document),
        metadata={"generator": str(document.get("asset", {}).get("generator", ""))},
    )
