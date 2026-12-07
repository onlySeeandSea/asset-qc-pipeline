"""Exercise dcc.blender_adapter against a minimal fake ``bpy`` module.

This checks the adapter's normalization logic (paths, kinds, quaternion order, unit
scale, evaluated-mesh cleanup) without Blender. The real ``bpy`` path is covered by
``tests/integration/blender_smoke.py`` when Blender is available.
"""

import sys
from types import SimpleNamespace as NS

import pytest

from core.scene import NodeKind
from dcc import blender_adapter
from tests.fixtures.gltf_builder import CUBE_POINTS, CUBE_QUADS


class FakeMeshData:
    def __init__(self) -> None:
        self.vertices = [NS(co=NS(x=p[0], y=p[1], z=p[2])) for p in CUBE_POINTS]
        self.polygons = [NS(vertices=q) for q in CUBE_QUADS]


class FakeObject:
    def __init__(self, name, type_, parent=None, quat=(1.0, 0.0, 0.0, 0.0), scale=(1, 1, 1)):
        self.name, self.type, self.parent = name, type_, parent
        self._quat, self._scale = quat, scale
        self.cleared = 0
        self.data = NS(bones=[])

    @property
    def matrix_basis(self):
        w, x, y, z = self._quat
        loc = NS(x=0.0, y=0.0, z=0.0)
        return NS(
            decompose=lambda: (
                loc,
                NS(w=w, x=x, y=y, z=z),
                NS(x=self._scale[0], y=self._scale[1], z=self._scale[2]),
            )
        )

    def evaluated_get(self, depsgraph):
        return self

    def to_mesh(self):
        return FakeMeshData()

    def to_mesh_clear(self):
        self.cleared += 1


@pytest.fixture
def fake_bpy(monkeypatch: pytest.MonkeyPatch):
    group = FakeObject("PRP_Crate_GRP", "EMPTY")
    geo = FakeObject("PRP_Crate_GEO", "MESH", parent=group, scale=(2, 2, 2))
    curve = FakeObject("RIG_Main_CTRL", "CURVE")
    module = NS(
        context=NS(
            scene=NS(
                objects=[geo, group, curve], unit_settings=NS(system="METRIC", scale_length=1.0)
            ),
            evaluated_depsgraph_get=lambda: "depsgraph",
        ),
        data=NS(images=[NS(filepath="//textures/crate.png")], libraries=[]),
        app=NS(version_string="4.2.3"),
    )
    monkeypatch.setitem(sys.modules, "bpy", module)
    return module, geo


def test_extract_scene_normalizes_objects(fake_bpy) -> None:
    _, geo = fake_bpy
    scene = blender_adapter.extract_scene("blender://test")
    by_path = {n.path: n for n in scene.nodes}
    assert list(by_path) == ["/PRP_Crate_GRP", "/PRP_Crate_GRP/PRP_Crate_GEO", "/RIG_Main_CTRL"]
    assert by_path["/PRP_Crate_GRP"].kind is NodeKind.GROUP
    assert by_path["/RIG_Main_CTRL"].kind is NodeKind.CONTROL
    mesh_node = by_path["/PRP_Crate_GRP/PRP_Crate_GEO"]
    assert mesh_node.kind is NodeKind.MESH and mesh_node.scale == (2, 2, 2)
    assert mesh_node.mesh is not None and mesh_node.mesh.triangle_count == 12
    assert geo.cleared == 1, "evaluated mesh must always be freed"
    assert scene.up_axis == "Z" and scene.meters_per_unit == 1.0
    assert scene.external_references == ("//textures/crate.png",)


def test_unitless_scene_has_no_unit_scale(fake_bpy) -> None:
    module, _ = fake_bpy
    module.context.scene.unit_settings = NS(system="NONE", scale_length=1.0)
    assert blender_adapter.extract_scene().meters_per_unit is None
