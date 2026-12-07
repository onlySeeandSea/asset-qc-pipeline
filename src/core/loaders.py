"""Loader registry: maps file extensions to adapter functions that return a Scene."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from core.errors import UnsupportedFormatError
from core.scene import Scene

SceneLoader = Callable[[Path, str], Scene]
"""``loader(path, asset_path) -> Scene``; ``asset_path`` is the relative report path."""


class LoaderRegistry:
    def __init__(self) -> None:
        self._loaders: dict[str, SceneLoader] = {}

    def register(self, extensions: tuple[str, ...], loader: SceneLoader) -> None:
        for ext in extensions:
            key = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
            self._loaders[key] = loader

    @property
    def extensions(self) -> frozenset[str]:
        return frozenset(self._loaders)

    def load(self, path: Path, asset_path: str) -> Scene:
        loader = self._loaders.get(path.suffix.lower())
        if loader is None:
            supported = ", ".join(sorted(self._loaders)) or "none"
            raise UnsupportedFormatError(
                f"Unsupported asset format '{path.suffix or path.name}' (supported: {supported})"
            )
        return loader(path, asset_path)
