"""Builders for small normalized scenes used across unit tests."""

from __future__ import annotations

from core.mathutil import IDENTITY_QUAT, Quat, Vec3
from core.scene import Mesh, NodeKind, Scene, SceneNode
from tests.fixtures.gltf_builder import cube

ASSET = "assets/props/crate.gltf"


def cube_mesh() -> Mesh:
    points, faces = cube()
    return Mesh(points=points, faces=faces)


def node(
    name: str,
    kind: NodeKind = NodeKind.GROUP,
    *,
    path: str | None = None,
    rotation: Quat = IDENTITY_QUAT,
    scale: Vec3 = (1.0, 1.0, 1.0),
    mesh: Mesh | None = None,
) -> SceneNode:
    return SceneNode(
        path=path or f"/{name}",
        name=name,
        kind=kind,
        rotation=rotation,
        scale=scale,
        mesh=mesh,
    )


def mesh_node(name: str = "PRP_Crate_GEO", mesh: Mesh | None = None, **kwargs: object) -> SceneNode:
    return node(name, NodeKind.MESH, mesh=mesh or cube_mesh(), **kwargs)  # type: ignore[arg-type]


def scene(
    *nodes: SceneNode,
    up_axis: str | None = "Y",
    meters_per_unit: float | None = 1.0,
    references: tuple[str, ...] = (),
) -> Scene:
    return Scene(
        asset_path=ASSET,
        source_format="test",
        up_axis=up_axis,
        meters_per_unit=meters_per_unit,
        nodes=nodes,
        external_references=references,
    )


def valid_scene() -> Scene:
    return scene(
        node("PRP_Crate_GRP"),
        mesh_node(path="/PRP_Crate_GRP/PRP_Crate_GEO"),
    )
