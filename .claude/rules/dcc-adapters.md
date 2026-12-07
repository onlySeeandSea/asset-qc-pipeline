---
paths:
  - "src/dcc/**/*.py"
---

# DCC adapter rules

These rules apply to every adapter under `src/dcc/`.

1. Prefer `bpy.data` over `bpy.ops`. Create, read and remove objects and meshes through
   the data API.
2. Avoid viewport-dependent operations (no `bpy.context.view_layer` selection tricks,
   no screen/area lookups).
3. When an operator is unavoidable, use an explicit context override
   (`with bpy.context.temp_override(...)`) and check the operator's return set.
4. Always execute Blender scripts with `--background`.
5. Always enforce `--python-exit-code 1` so a Python exception fails the process.
   Build commands with `dcc.runner.build_blender_command`, which adds both flags.
6. Clean up scenes and stages with `try...finally`: remove the objects and meshes you
   created, release USD stages.
7. Use free tools only. Do not add Maya, Houdini or other paid DCC adapters. Import
   `bpy` and `pxr` inside functions, not at module level, so the package imports
   without them.
8. Do not leak DCC-specific objects into core or validators. Convert everything to
   `core.scene.Scene`, `SceneNode` and `Mesh` (plain tuples of floats and ints).
9. Log adapter errors clearly with the `logging` module and raise
   `core.errors.AdapterError` with the asset path and the underlying cause.
10. Ensure adapters return normalized scene data: quaternion rotations `(w, x, y, z)`,
    explicit `up_axis` and `meters_per_unit` (or `None` when genuinely unknown, never a
    guessed default).
