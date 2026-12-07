"""Default file-format loaders (glTF and OpenUSD). No DCC application APIs."""

from __future__ import annotations

from core.loaders import LoaderRegistry
from dcc.gltf_adapter import load_gltf
from dcc.usd_adapter import USD_EXTENSIONS, load_usd

GLTF_EXTENSIONS = (".gltf", ".glb")


def default_loader_registry() -> LoaderRegistry:
    registry = LoaderRegistry()
    registry.register(GLTF_EXTENSIONS, load_gltf)
    registry.register(USD_EXTENSIONS, load_usd)
    return registry
