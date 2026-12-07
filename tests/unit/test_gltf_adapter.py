import base64
import json
import struct
from pathlib import Path

import pytest

from core.errors import AdapterError
from core.mathutil import rotation_angle_degrees
from core.scene import NodeKind
from dcc.gltf_adapter import faces_for_primitive, load_gltf, node_transform
from tests.fixtures.gltf_builder import GltfBuilder, cube, prop_asset, split_cube

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "assets"


def test_load_embedded_gltf() -> None:
    scene = load_gltf(FIXTURES / "valid" / "prp_crate.gltf", "prp_crate.gltf")
    assert scene.up_axis == "Y" and scene.meters_per_unit == 1.0
    assert scene.source_format == "gltf"
    assert [n.path for n in scene.nodes] == ["/PRP_Crate_GRP", "/PRP_Crate_GRP/PRP_Crate_GEO"]
    group, geo = scene.nodes
    assert group.kind is NodeKind.GROUP and group.translation == (0.0, 0.5, 0.0)
    assert geo.kind is NodeKind.MESH and geo.mesh is not None
    assert len(geo.mesh.points) == 24 and geo.mesh.triangle_count == 12


def test_load_glb() -> None:
    scene = load_gltf(FIXTURES / "valid" / "env_rock01.glb")
    assert scene.source_format == "glb"
    assert scene.triangle_count == 12


def test_gltf_and_glb_give_same_geometry(tmp_path: Path) -> None:
    builder, roots = prop_asset()
    a = load_gltf(builder.write_gltf(tmp_path / "a.gltf", roots))
    b = load_gltf(builder.write_glb(tmp_path / "b.glb", roots))
    assert [n.mesh for n in a.nodes] == [n.mesh for n in b.nodes]


def test_external_relative_buffer(tmp_path: Path) -> None:
    builder, roots = prop_asset()
    doc = builder.document(roots)
    payload = base64.b64decode(doc["buffers"][0]["uri"].split(",", 1)[1])
    (tmp_path / "crate.bin").write_bytes(payload)
    doc["buffers"][0]["uri"] = "crate.bin"
    (tmp_path / "crate.gltf").write_text(json.dumps(doc), encoding="utf-8")
    scene = load_gltf(tmp_path / "crate.gltf")
    assert scene.triangle_count == 12
    assert scene.external_references == ("crate.bin",)


def test_missing_external_buffer_is_adapter_error(tmp_path: Path) -> None:
    builder, roots = prop_asset()
    doc = builder.document(roots)
    doc["buffers"][0]["uri"] = "missing.bin"
    (tmp_path / "crate.gltf").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(AdapterError, match=r"missing\.bin"):
        load_gltf(tmp_path / "crate.gltf")


def test_matrix_transform_decomposition() -> None:
    # 90 degrees about Y with uniform scale 2, column-major.
    matrix = [0, 0, -2, 0, 0, 2, 0, 0, 2, 0, 0, 0, 5, 6, 7, 1]
    translation, rotation, scale = node_transform({"matrix": matrix})
    assert translation == (5, 6, 7)
    assert scale == pytest.approx((2, 2, 2))
    assert rotation_angle_degrees(rotation) == pytest.approx(90)


def test_trs_rotation_is_converted_to_wxyz() -> None:
    _, rotation, _ = node_transform({"rotation": [0.0, 0.0, 0.0, 1.0]})
    assert rotation == (1.0, 0.0, 0.0, 0.0)


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (4, [(0, 1, 2), (3, 4, 5)]),
        (5, [(0, 1, 2), (2, 1, 3), (2, 3, 4), (4, 3, 5)]),
        (6, [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 5)]),
        (1, []),
    ],
)
def test_primitive_modes(mode: int, expected: list[tuple[int, ...]]) -> None:
    assert faces_for_primitive(mode, list(range(6))) == expected


def test_skin_joints_and_unnamed_nodes(tmp_path: Path) -> None:
    builder = GltfBuilder()
    points, faces = cube()
    mesh = builder.add_mesh("m", points, faces)
    joint = builder.add_node("RIG_Root_JNT")
    unnamed = builder.add_node(None, mesh=mesh)
    root = builder.add_node("RIG_Body_GRP", children=[joint, unnamed])
    doc = builder.document([root])
    doc["skins"] = [{"joints": [joint]}]
    path = tmp_path / "rig.gltf"
    path.write_text(json.dumps(doc), encoding="utf-8")
    kinds = {n.path: (n.kind, n.name) for n in load_gltf(path).nodes}
    assert kinds["/RIG_Body_GRP/RIG_Root_JNT"] == (NodeKind.JOINT, "RIG_Root_JNT")
    assert kinds["/RIG_Body_GRP/node_1"] == (NodeKind.MESH, "")


def test_instanced_mesh_counts_per_instance(tmp_path: Path) -> None:
    builder = GltfBuilder()
    points, faces = split_cube()
    mesh = builder.add_mesh("m", points, faces)
    a = builder.add_node("PRP_A_GEO", mesh=mesh)
    b = builder.add_node("PRP_B_GEO", mesh=mesh)
    path = builder.write_gltf(tmp_path / "inst.gltf", [a, b])
    assert load_gltf(path).triangle_count == 24


@pytest.mark.parametrize(
    "content",
    [
        b"{ not json",
        b"[1, 2]",
        json.dumps({"asset": {"version": "1.0"}}).encode(),
        json.dumps({"asset": {"version": "2.0"}, "nodes": [{"mesh": 5}]}).encode(),
        b"glTF" + struct.pack("<II", 1, 12),
        b"glTF" + struct.pack("<II", 2, 999),
    ],
)
def test_malformed_files_raise_adapter_error(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "bad.gltf"
    path.write_bytes(content)
    with pytest.raises(AdapterError):
        load_gltf(path)


def test_sparse_accessor_rejected(tmp_path: Path) -> None:
    builder, roots = prop_asset()
    doc = builder.document(roots)
    doc["accessors"][0]["sparse"] = {"count": 1}
    path = tmp_path / "sparse.gltf"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(AdapterError, match="sparse"):
        load_gltf(path)


def test_hierarchy_cycle_rejected(tmp_path: Path) -> None:
    doc = {
        "asset": {"version": "2.0"},
        "nodes": [{"name": "A", "children": [1]}, {"name": "B", "children": [0]}],
        "scenes": [{"nodes": [0]}],
    }
    path = tmp_path / "cycle.gltf"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(AdapterError, match="twice"):
        load_gltf(path)
