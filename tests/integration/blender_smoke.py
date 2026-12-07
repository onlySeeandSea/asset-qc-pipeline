"""Blender headless smoke test. Runs inside Blender only:

    blender --background --factory-startup --python-exit-code 1 \
        --python tests/integration/blender_smoke.py [-- --report reports/blender_smoke.json]

It builds a lightweight procedural scene with ``bpy.data`` (no ``bpy.ops``, no viewport),
extracts it through ``dcc.blender_adapter``, runs the applicable validators, checks that
a deliberately broken object is caught, and removes everything it created in a
``finally`` block. Any failure raises, and ``--python-exit-code 1`` turns that into a
non-zero exit code.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

try:
    import bpy
except ImportError:
    sys.exit("blender_smoke.py must run inside Blender: blender --background --python ...")

from core.pipeline import validate_scene
from dcc.blender_adapter import extract_scene
from validators import default_registry
from validators.report import Severity, reports_to_dict, write_json_report

# Blender's world is Z-up, so COORD_UP_AXIS is checked separately (it must report Z).
APPLICABLE_RULES = ["NODE_NAMING", "XFORM_FROZEN", "GEOM_MANIFOLD", "TRI_BUDGET", "UNIT_SCALE"]

CUBE_POINTS = [
    (-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (-0.5, 0.5, -0.5),
    (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5),
]  # fmt: skip
CUBE_QUADS = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5)]


def log(message: str) -> None:
    print(f"[smoke] {message}", flush=True)


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(prog="blender_smoke.py")
    parser.add_argument("--report", type=Path, help="write the JSON QC report here")
    return parser.parse_args(argv)


class SceneBuilder:
    """Creates objects through bpy.data and remembers them for cleanup."""

    def __init__(self) -> None:
        self.objects: list[object] = []
        self.meshes: list[object] = []

    def mesh_object(self, name: str, quads: list[tuple[int, ...]], parent: object = None) -> object:
        mesh = bpy.data.meshes.new(f"{name}_mesh")
        self.meshes.append(mesh)
        mesh.from_pydata(CUBE_POINTS, [], quads)
        mesh.update()
        return self._link(bpy.data.objects.new(name, mesh), parent)

    def empty(self, name: str) -> object:
        return self._link(bpy.data.objects.new(name, None), None)

    def _link(self, obj: object, parent: object) -> object:
        self.objects.append(obj)
        bpy.context.scene.collection.objects.link(obj)
        if parent is not None:
            obj.parent = parent  # type: ignore[attr-defined]
        return obj

    def cleanup(self) -> None:
        for obj in reversed(self.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        for mesh in self.meshes:
            bpy.data.meshes.remove(mesh)
        self.objects.clear()
        self.meshes.clear()


def main() -> None:
    args = parse_args()
    log(f"Blender {bpy.app.version_string}, background={bpy.app.background}")
    if not bpy.app.background:
        raise RuntimeError("Run with --background; the smoke test never uses the GUI")

    validators = default_registry.create(include=APPLICABLE_RULES)
    builder = SceneBuilder()
    try:
        group = builder.empty("PRP_Crate_GRP")
        crate = builder.mesh_object("PRP_Crate_GEO", CUBE_QUADS, parent=group)
        bpy.context.view_layer.update()

        valid_scene = extract_scene("blender://smoke/valid", objects=[group, crate])
        log(f"extracted {len(valid_scene.nodes)} nodes, {valid_scene.triangle_count} triangles")
        valid_report = validate_scene(valid_scene, validators)
        if valid_report.has_failures(Severity.ERROR):
            raise RuntimeError(f"valid scene failed QC: {valid_report.to_dict()}")
        if valid_scene.triangle_count != 12 or valid_scene.up_axis != "Z":
            raise RuntimeError("adapter returned unexpected scene data")

        up_axis = default_registry.create(include=["COORD_UP_AXIS"])
        if not validate_scene(valid_scene, up_axis).has_failures():
            raise RuntimeError("COORD_UP_AXIS should flag Blender's native Z-up scene")

        broken = builder.mesh_object("broken crate", CUBE_QUADS[:-1])  # bad name, open mesh
        broken.scale = (2.0, 2.0, 2.0)  # type: ignore[attr-defined]
        bpy.context.view_layer.update()
        broken_report = validate_scene(
            extract_scene("blender://smoke/broken", objects=[broken]), validators
        )
        caught = set(broken_report.failed_checks)
        expected = {"NODE_NAMING", "XFORM_FROZEN", "GEOM_MANIFOLD"}
        if caught != expected:
            raise RuntimeError(f"broken object: expected failures {expected}, got {caught}")

        if args.report:
            write_json_report(reports_to_dict([valid_report, broken_report]), args.report)
            log(f"report written to {args.report}")
        print(json.dumps(valid_report.to_dict(), indent=2))
        log("PASS")
    finally:
        builder.cleanup()
        log("scene cleaned up")


main()
