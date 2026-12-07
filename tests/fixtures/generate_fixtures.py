"""Regenerate the committed QC fixtures under ``tests/fixtures/assets/``.

Run from the project root:  python tests/fixtures/generate_fixtures.py

Layout:
    assets/valid/          glTF/GLB assets that must pass every rule (exit code 0)
    assets/invalid/        glTF assets that each break at least one rule (exit code 1)
    assets/usd/valid/      USDA assets that must pass (needs usd-core)
    assets/usd/invalid/    USDA assets that must fail (needs usd-core)

Every file is a few kilobytes. Over-budget meshes are generated at test time instead
of being committed.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.fixtures.gltf_builder import finned_cube, open_box, prop_asset

ASSETS = Path(__file__).resolve().parent / "assets"
MAX_FIXTURE_BYTES = 1_000_000

CUBE_USDA_MESH = """\
        int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]
        int[] faceVertexIndices = [0, 3, 2, 1, 4, 5, 6, 7, 0, 1, 5, 4, 3, 7, 6, 2, 0, 4, 7, 3, 1, 2, 6, 5]
        point3f[] points = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (-0.5, 0.5, -0.5), (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
        uniform token subdivisionScheme = "none"
"""  # noqa: E501

USD_VALID = f"""\
#usda 1.0
(
    defaultPrim = "PRP_Crate_GRP"
    metersPerUnit = 1
    upAxis = "Y"
)

def Xform "PRP_Crate_GRP" (
    kind = "component"
)
{{
    double3 xformOp:translate = (0, 0.5, 0)
    uniform token[] xformOpOrder = ["xformOp:translate"]

    def Mesh "PRP_Crate_GEO"
    {{
{CUBE_USDA_MESH}    }}
}}
"""

USD_ZUP_CM = f"""\
#usda 1.0
(
    defaultPrim = "crate_grp"
    metersPerUnit = 0.01
    upAxis = "Z"
)

def Xform "crate_grp"
{{
    float3 xformOp:rotateXYZ = (90, 0, 0)
    float3 xformOp:scale = (100, 100, 100)
    uniform token[] xformOpOrder = ["xformOp:rotateXYZ", "xformOp:scale"]

    def Mesh "PRP_Crate_GEO"
    {{
{CUBE_USDA_MESH}    }}
}}
"""

USD_NO_METADATA = f"""\
#usda 1.0
(
    defaultPrim = "PRP_Crate_GRP"
)

def Xform "PRP_Crate_GRP"
{{
    def Mesh "PRP_Crate_GEO"
    {{
{CUBE_USDA_MESH}    }}
}}
"""


def generate(assets: Path = ASSETS) -> list[Path]:
    written: list[Path] = []
    valid, invalid = assets / "valid", assets / "invalid"

    builder, roots = prop_asset("PRP", "Crate", group_props={"translation": [0.0, 0.5, 0.0]})
    written.append(builder.write_gltf(valid / "prp_crate.gltf", roots))
    builder, roots = prop_asset("ENV", "Rock01")
    written.append(builder.write_glb(valid / "env_rock01.glb", roots))

    builder, roots = prop_asset(group_name="crate_grp", mesh_name="PRP_Crate_geo")
    written.append(builder.write_gltf(invalid / "bad_names.gltf", roots))
    builder, roots = prop_asset(
        group_props={"rotation": [0.0, 0.7071068, 0.0, 0.7071068]},
        mesh_props={"scale": [2.0, 2.0, 2.0]},
    )
    written.append(builder.write_gltf(invalid / "unfrozen_transforms.gltf", roots))
    builder, roots = prop_asset(geometry=finned_cube())
    written.append(builder.write_gltf(invalid / "non_manifold.gltf", roots))
    builder, roots = prop_asset(geometry=open_box())
    written.append(builder.write_gltf(invalid / "open_mesh.gltf", roots))
    builder, roots = prop_asset()
    builder.add_image("C:/Users/artist/textures/crate_diffuse.png")
    written.append(builder.write_gltf(invalid / "absolute_texture_path.gltf", roots))

    for relative, text in {
        "usd/valid/prp_crate.usda": USD_VALID,
        "usd/invalid/zup_centimeters.usda": USD_ZUP_CM,
        "usd/invalid/missing_stage_metadata.usda": USD_NO_METADATA,
    }.items():
        target = assets / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        written.append(target)

    for path in written:
        if path.stat().st_size >= MAX_FIXTURE_BYTES:
            raise SystemExit(f"Fixture too large (>= 1 MB): {path}")
    return written


if __name__ == "__main__":
    for path in generate():
        print(f"{path.stat().st_size:>8} B  {path.relative_to(ASSETS.parent).as_posix()}")
