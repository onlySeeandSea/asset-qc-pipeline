"""OpenUSD adapter (``.usd``, ``.usda``, ``.usdc``) built on Pixar's ``pxr`` API.

``pxr`` comes from the optional ``usd-core`` package (``pip install -e ".[usd]"``) or
from a DCC's bundled USD. It is imported inside :func:`load_usd` so the rest of the
package works without it.

Up axis and unit scale are only reported when they are *authored* on the stage; the
``UsdGeom`` fallback values (Y and 0.01) do not count as identifying them.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from core.errors import AdapterError
from core.mathutil import Quat, Vec3, decompose_basis
from core.scene import Mesh, NodeKind, Scene, SceneNode

log = logging.getLogger(__name__)

USD_EXTENSIONS = (".usd", ".usda", ".usdc")


def faces_from_counts(counts: Sequence[int], indices: Sequence[int]) -> tuple[tuple[int, ...], ...]:
    """Split ``faceVertexIndices`` into faces using ``faceVertexCounts``."""
    if sum(counts) != len(indices):
        raise AdapterError(
            f"faceVertexCounts sum to {sum(counts)} but there are {len(indices)} indices"
        )
    faces: list[tuple[int, ...]] = []
    offset = 0
    for count in counts:
        faces.append(tuple(int(i) for i in indices[offset : offset + count]))
        offset += count
    return tuple(faces)


def decompose_row_vector_matrix(rows: Sequence[Sequence[float]]) -> tuple[Vec3, Quat, Vec3]:
    """``(translation, rotation, scale)`` from a USD ``GfMatrix4d`` (row-vector convention).

    In USD rows 0-2 are the images of the X, Y and Z axes and row 3 is the translation.
    """
    x = (float(rows[0][0]), float(rows[0][1]), float(rows[0][2]))
    y = (float(rows[1][0]), float(rows[1][1]), float(rows[1][2]))
    z = (float(rows[2][0]), float(rows[2][1]), float(rows[2][2]))
    rotation, scale = decompose_basis(x, y, z)
    return (float(rows[3][0]), float(rows[3][1]), float(rows[3][2])), rotation, scale


def _layer_references(layer: Any) -> list[str]:
    getter = getattr(layer, "GetCompositionAssetDependencies", None) or getattr(
        layer, "GetExternalReferences", None
    )
    return [str(ref) for ref in getter()] if getter else []


def load_usd(path: Path, asset_path: str | None = None) -> Scene:
    """Open a USD stage and normalize it into a :class:`Scene`."""
    asset_path = asset_path or path.as_posix()
    try:
        from pxr import Usd, UsdGeom, UsdSkel
    except ImportError as exc:
        raise AdapterError(
            'OpenUSD support needs the optional usd-core package: pip install -e ".[usd]"'
        ) from exc

    try:
        stage = Usd.Stage.Open(str(path), Usd.Stage.LoadAll)
    except Exception as exc:  # pxr raises Tf.ErrorException, which has no stable import
        raise AdapterError(f"Cannot open USD stage: {exc}") from exc
    if stage is None:
        raise AdapterError("Cannot open USD stage")

    try:
        up_axis = (
            str(UsdGeom.GetStageUpAxis(stage))
            if stage.HasAuthoredMetadata(UsdGeom.Tokens.upAxis)
            else None
        )
        meters_per_unit = (
            float(UsdGeom.GetStageMetersPerUnit(stage))
            if UsdGeom.StageHasAuthoredMetersPerUnit(stage)
            else None
        )
        nodes: list[SceneNode] = []
        for prim in stage.Traverse():
            nodes.extend(_prim_nodes(prim, Usd, UsdGeom, UsdSkel))
        references = [ref for layer in stage.GetUsedLayers() for ref in _layer_references(layer)]
        return Scene(
            asset_path=asset_path,
            source_format="usd",
            up_axis=up_axis,
            meters_per_unit=meters_per_unit,
            nodes=tuple(nodes),
            external_references=tuple(dict.fromkeys(references)),
        )
    except AdapterError:
        raise
    except Exception as exc:  # normalize pxr errors into one adapter error
        log.exception("USD normalization failed for %s", asset_path)
        raise AdapterError(f"Cannot normalize USD stage: {exc}") from exc
    finally:
        del stage  # release the stage and its layers


def _prim_nodes(prim: Any, Usd: Any, UsdGeom: Any, UsdSkel: Any) -> list[SceneNode]:
    path = str(prim.GetPath())
    name = str(prim.GetName())
    if prim.IsA(UsdSkel.Skeleton):
        joints = UsdSkel.Skeleton(prim).GetJointsAttr().Get() or []
        return [
            SceneNode(
                path=f"{path}/{joint}", name=str(joint).rsplit("/", 1)[-1], kind=NodeKind.JOINT
            )
            for joint in joints
        ]
    if not prim.IsA(UsdGeom.Xformable):
        return []

    matrix = UsdGeom.Xformable(prim).GetLocalTransformation(Usd.TimeCode.Default())
    translation, rotation, scale = decompose_row_vector_matrix(matrix)
    mesh = None
    if prim.IsA(UsdGeom.Mesh):
        geom = UsdGeom.Mesh(prim)
        points = geom.GetPointsAttr().Get() or []
        counts = geom.GetFaceVertexCountsAttr().Get() or []
        indices = geom.GetFaceVertexIndicesAttr().Get() or []
        mesh = Mesh(
            points=tuple((float(p[0]), float(p[1]), float(p[2])) for p in points),
            faces=faces_from_counts(list(counts), list(indices)),
        )
        kind = NodeKind.MESH
    elif prim.GetTypeName() == "Xform":
        kind = NodeKind.GROUP
    else:
        kind = NodeKind.OTHER  # cameras, lights, curves, other gprims
    return [
        SceneNode(
            path=path,
            name=name,
            kind=kind,
            translation=translation,
            rotation=rotation,
            scale=scale,
            mesh=mesh,
        )
    ]
