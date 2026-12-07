from dataclasses import replace

from core.config import MeshPolicy, ValidationConfig
from core.scene import Mesh
from tests.fixtures.gltf_builder import cube, finned_cube, grid, open_box, split_cube
from tests.helpers import mesh_node, scene
from validators.geometry import ManifoldGeometryValidator, analyze_mesh, weld_points
from validators.report import Severity


def mesh(geometry) -> Mesh:
    points, faces = geometry
    return Mesh(points=points, faces=faces)


def run(m: Mesh, policy: MeshPolicy = MeshPolicy.CLOSED):
    config = replace(ValidationConfig(), mesh_policy=policy)
    return ManifoldGeometryValidator(config).validate(scene(mesh_node(mesh=m)))


def test_closed_cube_passes() -> None:
    assert run(mesh(cube())) == []


def test_split_cube_passes_after_welding() -> None:
    assert run(mesh(split_cube())) == []


def test_quad_cube_passes() -> None:
    from tests.fixtures.gltf_builder import CUBE_POINTS, CUBE_QUADS

    assert run(Mesh(CUBE_POINTS, CUBE_QUADS)) == []


def test_non_manifold_edge_fails() -> None:
    results = run(mesh(finned_cube()), MeshPolicy.OPEN)
    (result,) = results
    assert result.severity is Severity.ERROR
    assert "non-manifold" in result.message
    assert result.details is not None and result.details["samples"] == [[0, 1]]


def test_boundary_fails_under_closed_policy() -> None:
    (result,) = run(mesh(open_box()))
    assert "boundary" in result.message
    assert result.details is not None and result.details["count"] == 4


def test_boundary_allowed_under_open_policy() -> None:
    assert run(mesh(open_box()), MeshPolicy.OPEN) == []
    assert run(mesh(grid(3)), MeshPolicy.OPEN) == []


def test_invalid_faces_fail() -> None:
    points, faces = cube()
    bad = Mesh(points, (*faces, (0, 1, 99), (2, 2, 3)))
    (result,) = run(bad)
    assert "invalid face" in result.message
    assert result.details is not None and result.details["count"] == 2


def test_inconsistent_winding_is_warning() -> None:
    points, faces = cube()
    flipped = (tuple(reversed(faces[0])), *faces[1:])
    (result,) = run(Mesh(points, flipped))
    assert result.severity is Severity.WARNING
    assert "winding" in result.message


def test_weld_points_merges_coincident_positions() -> None:
    points = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 0.0, 1e-9))
    assert weld_points(points, 1e-6) == [0, 1, 0, 1]


def test_analyze_mesh_counts() -> None:
    topo = analyze_mesh(mesh(finned_cube()), 1e-6)
    assert topo.non_manifold_edges == [(0, 1)]
    assert len(topo.boundary_edges) == 2


def test_mesh_without_faces_passes() -> None:
    assert run(Mesh(((0.0, 0.0, 0.0),), ())) == []
