import pytest

from core.scene import NodeKind
from tests.helpers import mesh_node, node, scene
from validators.naming import NamingValidator
from validators.report import Severity


def run(*names: str, kind: NodeKind = NodeKind.GROUP):
    return NamingValidator().validate(scene(*(node(n, kind) for n in names)))


@pytest.mark.parametrize(
    "name",
    [
        "CHR_Hero_GEO",
        "ENV_Rock01_GRP",
        "PRP_Crate_JNT",
        "RIG_Arm_CTRL",
        "AB_x_GEO",
        "ABCD_a1B2_GRP",
    ],
)
def test_valid_names_pass(name: str) -> None:
    assert run(name) == []


@pytest.mark.parametrize(
    "name",
    [
        "chr_Hero_GEO",  # lowercase prefix: case-sensitive
        "CHR_Hero_geo",  # lowercase suffix
        "A_Hero_GEO",  # prefix too short
        "ABCDE_Hero_GEO",  # prefix too long
        "CHR_Hero_MESH",  # unknown suffix
        "CHR__GEO",  # empty base name
        "CHR_Hero-01_GEO",  # dash not allowed
        "CHR_Hero_Arm_GEO",  # extra underscore section
        "CHR_Hero_GEO\n",  # trailing newline must not slip past '$'
        " CHR_Hero_GEO",
        "",
    ],
)
def test_invalid_names_fail(name: str) -> None:
    results = run(name)
    assert len(results) == 1
    record = results[0]
    assert record.rule_id == "NODE_NAMING"
    assert record.severity is Severity.ERROR
    assert record.node == f"/{name}"


def test_other_nodes_are_not_checked() -> None:
    assert run("camera1", kind=NodeKind.OTHER) == []


def test_all_applicable_kinds_checked() -> None:
    nodes = [node("bad", kind) for kind in (NodeKind.GROUP, NodeKind.JOINT, NodeKind.CONTROL)]
    results = NamingValidator().validate(scene(*nodes, mesh_node("bad_mesh")))
    assert len(results) == 4


def test_validation_never_renames() -> None:
    s = scene(node("crate"))
    NamingValidator().validate(s)
    assert s.nodes[0].name == "crate"


def test_unnamed_node_message() -> None:
    (result,) = run("")
    assert "<unnamed>" in result.message
