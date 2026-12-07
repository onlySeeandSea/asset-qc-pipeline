from core.mathutil import euler_degrees_to_quat
from core.scene import NodeKind
from tests.helpers import mesh_node, node, scene
from validators.transforms import FrozenTransformValidator


def run(*nodes):
    return FrozenTransformValidator().validate(scene(*nodes))


def test_frozen_nodes_pass() -> None:
    assert run(node("PRP_Crate_GRP"), mesh_node()) == []


def test_rotated_group_fails() -> None:
    (result,) = run(node("PRP_Crate_GRP", rotation=euler_degrees_to_quat((0, 45, 0))))
    assert result.rule_id == "XFORM_FROZEN"
    assert "45 deg" in result.message
    assert result.node == "/PRP_Crate_GRP"


def test_scaled_mesh_fails() -> None:
    (result,) = run(mesh_node(scale=(1.0, 2.0, 1.0)))
    assert "scale (1, 2, 1)" in result.message


def test_rotated_and_scaled_reports_one_record_per_node() -> None:
    results = run(mesh_node(rotation=euler_degrees_to_quat((10, 0, 0)), scale=(3.0, 3.0, 3.0)))
    assert len(results) == 1
    assert "rotation" in results[0].message and "scale" in results[0].message


def test_negative_scale_fails() -> None:
    assert len(run(mesh_node(scale=(-1.0, 1.0, 1.0)))) == 1


def test_within_tolerance_passes() -> None:
    assert run(mesh_node(scale=(1.00005, 1.0, 0.99995))) == []


def test_controls_are_checked() -> None:
    assert len(run(node("RIG_Arm_CTRL", NodeKind.CONTROL, scale=(2.0, 2.0, 2.0)))) == 1


def test_joints_and_other_nodes_are_exempt() -> None:
    rotated = euler_degrees_to_quat((0, 0, 30))
    assert run(node("RIG_Arm_JNT", NodeKind.JOINT, rotation=rotated)) == []
    assert run(node("camera", NodeKind.OTHER, rotation=rotated)) == []


def test_flipped_quaternion_sign_is_identity() -> None:
    assert run(node("PRP_Crate_GRP", rotation=(-1.0, 0.0, 0.0, 0.0))) == []
