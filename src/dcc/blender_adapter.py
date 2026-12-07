"""Blender adapter. Runs inside Blender (``blender --background``) only.

Uses the ``bpy.data`` API and evaluated meshes; never ``bpy.ops`` or the viewport.
``bpy`` is imported inside functions so this module can be imported (and its pure
helpers tested) without Blender.

Blender is Z-up, so a native Blender scene reports ``up_axis="Z"`` and fails
``COORD_UP_AXIS`` until it is exported with axis conversion. That is intentional:
the adapter reports what the scene is, not what it should be.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from core.errors import AdapterError
from core.mathutil import normalize_quat
from core.scene import Mesh, NodeKind, Scene, SceneNode, join_path

log = logging.getLogger(__name__)

OBJECT_KINDS = {
    "MESH": NodeKind.MESH,
    "EMPTY": NodeKind.GROUP,
    "ARMATURE": NodeKind.GROUP,
    "CURVE": NodeKind.CONTROL,
}


def blender_meters_per_unit(unit_system: str, scale_length: float) -> float | None:
    """Meters per Blender unit. ``NONE`` (unitless) means the scale is not explicit."""
    if unit_system == "NONE":
        return None
    return float(scale_length)


def object_path(obj: Any) -> str:
    names = []
    current = obj
    while current is not None:
        names.append(current.name)
        current = current.parent
    path = ""
    for name in reversed(names):
        path = join_path(path, name)
    return path


def _mesh_from_object(obj: Any, depsgraph: Any | None) -> Mesh:
    """Read the (modifier-evaluated) mesh and always free the temporary copy."""
    source = obj.evaluated_get(depsgraph) if depsgraph is not None else obj
    mesh = source.to_mesh()
    try:
        points = tuple((v.co.x, v.co.y, v.co.z) for v in mesh.vertices)
        faces = tuple(tuple(p.vertices) for p in mesh.polygons)
        return Mesh(points=points, faces=faces)
    finally:
        source.to_mesh_clear()


def _object_node(obj: Any, depsgraph: Any | None) -> SceneNode:
    location, quaternion, scale = obj.matrix_basis.decompose()
    kind = OBJECT_KINDS.get(obj.type, NodeKind.OTHER)
    return SceneNode(
        path=object_path(obj),
        name=obj.name,
        kind=kind,
        translation=(location.x, location.y, location.z),
        rotation=normalize_quat((quaternion.w, quaternion.x, quaternion.y, quaternion.z)),
        scale=(scale.x, scale.y, scale.z),
        mesh=_mesh_from_object(obj, depsgraph) if obj.type == "MESH" else None,
    )


def _bone_nodes(armature: Any) -> list[SceneNode]:
    base = object_path(armature)
    nodes = []
    for bone in armature.data.bones:
        chain = []
        current = bone
        while current is not None:
            chain.append(current.name)
            current = current.parent
        nodes.append(
            SceneNode(
                path=f"{base}/{'/'.join(reversed(chain))}", name=bone.name, kind=NodeKind.JOINT
            )
        )
    return nodes


def extract_scene(
    asset_path: str = "blender://current-scene",
    objects: Iterable[Any] | None = None,
    *,
    evaluate_modifiers: bool = True,
) -> Scene:
    """Normalize the current Blender scene (or the given objects) into a :class:`Scene`."""
    try:
        import bpy
    except ImportError as exc:
        raise AdapterError("extract_scene must run inside Blender (blender --background)") from exc

    try:
        scene = bpy.context.scene
        depsgraph = bpy.context.evaluated_depsgraph_get() if evaluate_modifiers else None
        selected = list(objects) if objects is not None else list(scene.objects)
        nodes: list[SceneNode] = []
        for obj in sorted(selected, key=object_path):
            nodes.append(_object_node(obj, depsgraph))
            if obj.type == "ARMATURE":
                nodes.extend(_bone_nodes(obj))
        references = [img.filepath for img in bpy.data.images if img.filepath]
        references += [lib.filepath for lib in bpy.data.libraries if lib.filepath]
        units = scene.unit_settings
        return Scene(
            asset_path=asset_path,
            source_format="blender",
            up_axis="Z",  # Blender's world is always Z-up
            meters_per_unit=blender_meters_per_unit(units.system, units.scale_length),
            nodes=tuple(nodes),
            external_references=tuple(references),
            metadata={"blender_version": bpy.app.version_string},
        )
    except AdapterError:
        raise
    except Exception as exc:  # bpy raises RuntimeError/ReferenceError/AttributeError
        log.exception("Blender scene extraction failed")
        raise AdapterError(f"Blender scene extraction failed: {exc}") from exc
