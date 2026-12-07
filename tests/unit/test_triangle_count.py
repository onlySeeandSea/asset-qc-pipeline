from dataclasses import replace

from core.config import ValidationConfig
from core.scene import Mesh
from tests.fixtures.gltf_builder import CUBE_POINTS, CUBE_QUADS, grid
from tests.helpers import mesh_node, scene
from validators.triangle_count import TriangleBudgetValidator


def grid_node(name: str, cells: int):
    points, faces = grid(cells)
    return mesh_node(name, Mesh(points, faces))


def test_default_budget_matches_requirements() -> None:
    assert ValidationConfig().triangle_budget == 50_000


def test_under_budget_passes() -> None:
    assert TriangleBudgetValidator().validate(scene(grid_node("PRP_Big_GEO", 150))) == []  # 45k


def test_exactly_at_budget_passes() -> None:
    config = replace(ValidationConfig(), triangle_budget=18)
    assert TriangleBudgetValidator(config).validate(scene(grid_node("PRP_A_GEO", 3))) == []


def test_over_budget_fails() -> None:
    (result,) = TriangleBudgetValidator().validate(scene(grid_node("PRP_Big_GEO", 159)))
    assert result.rule_id == "TRI_BUDGET"
    assert result.details is not None
    assert result.details["triangles"] == 2 * 159 * 159
    assert result.details["budget"] == 50_000


def test_budget_is_per_asset_across_meshes() -> None:
    nodes = [grid_node(f"PRP_Part{i}_GEO", 100) for i in range(3)]  # 3 x 20k
    (result,) = TriangleBudgetValidator().validate(scene(*nodes))
    assert result.details is not None and result.details["triangles"] == 60_000


def test_ngons_count_as_triangulated() -> None:
    quad_cube = mesh_node(mesh=Mesh(CUBE_POINTS, CUBE_QUADS))
    assert scene(quad_cube).triangle_count == 12
