import pytest

from core.config import ValidationConfig
from core.errors import UsageError
from core.scene import Scene
from validators import BaseValidator, default_registry
from validators.registry import ValidatorRegistry
from validators.report import QCResult

EXPECTED_RULES = {
    "COORD_UP_AXIS",
    "UNIT_SCALE",
    "XFORM_FROZEN",
    "GEOM_MANIFOLD",
    "TRI_BUDGET",
    "NODE_NAMING",
    "PATH_PORTABILITY",
}


class AlwaysFails(BaseValidator):
    rule_id = "TEST_ALWAYS_FAILS"
    description = "test"

    def validate(self, scene: Scene) -> list[QCResult]:
        return [self.result(scene, "always fails")]


def test_default_registry_has_all_required_rules() -> None:
    assert set(default_registry.rule_ids) == EXPECTED_RULES


def test_every_validator_subclasses_base_and_has_description() -> None:
    for rule_id in default_registry.rule_ids:
        cls = default_registry.get(rule_id)
        assert issubclass(cls, BaseValidator)
        assert cls.rule_id == rule_id
        assert cls.description


def test_register_and_create() -> None:
    registry = ValidatorRegistry()
    registry.register(AlwaysFails)
    (validator,) = registry.create(ValidationConfig())
    assert isinstance(validator, AlwaysFails)
    assert "TEST_ALWAYS_FAILS" in registry and len(registry) == 1


def test_registering_same_class_twice_is_idempotent() -> None:
    registry = ValidatorRegistry()
    registry.register(AlwaysFails)
    registry.register(AlwaysFails)
    assert len(registry) == 1


def test_duplicate_rule_id_rejected() -> None:
    registry = ValidatorRegistry()
    registry.register(AlwaysFails)

    class Other(AlwaysFails):
        pass

    with pytest.raises(ValueError, match="Duplicate rule_id"):
        registry.register(Other)


def test_invalid_rule_id_rejected() -> None:
    class BadId(AlwaysFails):
        rule_id = "lowercase"

    with pytest.raises(ValueError, match="upper-case"):
        ValidatorRegistry().register(BadId)


def test_include_and_exclude() -> None:
    created = default_registry.create(include=["NODE_NAMING", "TRI_BUDGET"], exclude=["TRI_BUDGET"])
    assert [v.rule_id for v in created] == ["NODE_NAMING"]


def test_unknown_rule_id_is_usage_error() -> None:
    with pytest.raises(UsageError, match="NOPE"):
        default_registry.create(include=["NOPE"])


def test_config_is_passed_to_validators() -> None:
    config = ValidationConfig(triangle_budget=10)
    (validator,) = default_registry.create(config, include=["TRI_BUDGET"])
    assert validator.config.triangle_budget == 10
