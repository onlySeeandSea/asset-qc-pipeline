"""Central registry of validator classes.

New validators register themselves with the ``@register`` decorator; the pipeline asks
the registry for instances and never needs to change when a rule is added.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import TypeVar

from core.config import ValidationConfig
from core.errors import UsageError
from validators.base import BaseValidator

_RULE_ID = re.compile(r"^[A-Z][A-Z0-9_]*$")
V = TypeVar("V", bound=type[BaseValidator])


class ValidatorRegistry:
    def __init__(self) -> None:
        self._classes: dict[str, type[BaseValidator]] = {}

    def register(self, cls: V) -> V:
        rule_id = getattr(cls, "rule_id", None)
        if not isinstance(rule_id, str) or not _RULE_ID.match(rule_id):
            raise ValueError(f"{cls.__name__} needs an upper-case rule_id, got {rule_id!r}")
        existing = self._classes.get(rule_id)
        if existing is not None and existing is not cls:
            raise ValueError(
                f"Duplicate rule_id {rule_id!r}: {existing.__name__} and {cls.__name__}"
            )
        self._classes[rule_id] = cls
        return cls

    def __contains__(self, rule_id: object) -> bool:
        return rule_id in self._classes

    def __len__(self) -> int:
        return len(self._classes)

    @property
    def rule_ids(self) -> list[str]:
        return list(self._classes)

    def get(self, rule_id: str) -> type[BaseValidator]:
        try:
            return self._classes[rule_id]
        except KeyError:
            raise UsageError(f"Unknown rule id: {rule_id}") from None

    def create(
        self,
        config: ValidationConfig | None = None,
        include: Iterable[str] | None = None,
        exclude: Iterable[str] = (),
    ) -> list[BaseValidator]:
        """Instantiate validators in registration order, optionally filtered by rule id."""
        selected = list(include) if include is not None else self.rule_ids
        excluded = set(exclude)
        for rule_id in [*selected, *excluded]:
            self.get(rule_id)  # raises UsageError for unknown ids
        config = config or ValidationConfig()
        return [self._classes[r](config) for r in selected if r not in excluded]


default_registry = ValidatorRegistry()


def register(cls: V) -> V:
    """Class decorator that adds a validator to :data:`default_registry`."""
    return default_registry.register(cls)
