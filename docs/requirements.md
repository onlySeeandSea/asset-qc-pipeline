# Asset QC Requirements

This document is the **authoritative specification** for asset quality control in this
pipeline. Code, tests, CI and documentation must agree with it. When they disagree,
this document wins and the code is fixed (or this document is changed deliberately,
in the same change, with the reason stated in the commit).

## 1. Asset QC specifications

### 1.1 Coordinate system

- Assets use a **Y-up** coordinate system.
- Every asset must **identify** Y as its up axis. An asset whose up axis is unknown
  fails, even if it happens to be authored Y-up.
  - OpenUSD: the `upAxis` layer metadata must be authored and equal `"Y"`. The
    `UsdGeom` fallback value does not count as identifying the axis.
  - glTF 2.0: Y-up is fixed by the glTF 2.0 specification, so glTF assets identify Y-up
    by definition.
  - DCC scenes: the Blender adapter reports Blender's actual up axis (Z), so a
    Blender scene therefore fails this
    rule until it is exported with axis conversion.

### 1.2 Measurement units

- **One unit equals one meter** (`meters_per_unit == 1.0`, tolerance `1e-6`).
- Unit conversion must be **explicit**. An asset whose unit scale is unknown fails.
  - OpenUSD: `metersPerUnit` must be authored. The `UsdGeom` fallback (0.01) does not count.
  - glTF 2.0: meters are fixed by the glTF 2.0 specification.
  - DCC scenes: the Blender adapter converts the scene unit scale to meters explicitly
    (`scale_length`); a unitless (`NONE`) scene is not explicit.

### 1.3 Frozen transforms

All applicable nodes must have:

- Scale: `(1, 1, 1)`
- Rotation: `(0, 0, 0)` (identity quaternion)

Comparison tolerance is `1e-4`. Translation is **not** checked.

**Applicable nodes** (default policy): nodes of kind `mesh`, `group` and `control`.
Joints (`JNT`) are exempt because joint orientation is a legitimate rest-pose value.
Nodes of kind `other` (materials, cameras, lights, scopes) are exempt.

### 1.4 Geometry

- Geometry must be **manifold**.
- Before topology analysis, vertices with coincident positions (within `1e-6`) are
  welded, because glTF and many exporters split vertices at UV and normal seams.
- Detected per mesh:
  - **Non-manifold edges**: an edge shared by more than two faces → `ERROR`.
  - **Boundary edges**: an edge used by exactly one face. Handled by the **mesh policy**:
    - `closed` (default): boundary edges → `ERROR`. Props must be watertight.
    - `open`: boundary edges are allowed (cards, planes, foliage).
  - **Invalid faces**: fewer than three distinct vertices, or an index outside the
    vertex list → `ERROR`.
  - **Inconsistent winding**: two faces traverse a shared edge in the same direction
    → `WARNING`.

### 1.5 Triangle budget

- Maximum **50,000 triangles per prop**. One asset file is one prop.
- Polygons are counted as triangulated (an n-gon counts as `n - 2` triangles).
- Instanced meshes count once per instance (they are rendered once per instance).

### 1.6 Strict naming convention

Node names must match this exact regular expression:

```
^[A-Z]{2,4}_[a-zA-Z0-9]+_(GEO|GRP|JNT|CTRL)$
```

Examples that pass: `CHR_Hero_GEO`, `ENV_Rock01_GRP`, `PRP_Crate_JNT`.

- Validation is **case-sensitive** (`chr_Hero_GEO` and `CHR_Hero_geo` fail).
- Applies to nodes of kind `mesh`, `group`, `joint` and `control`.
- Unnamed nodes fail.
- Validation **never renames** anything. It only reports.

### 1.7 Portable paths

- External references (glTF buffer and image URIs, USD sublayers, references and
  payloads) must be relative paths or resolver identifiers.
- Absolute paths, Windows drive letters (`C:\...`, `D:/...`) and UNC paths
  (`\\server\share`) fail.

## 2. Requirements table

| Rule ID | Description | Severity | Acceptance criteria |
|---|---|---|---|
| `COORD_UP_AXIS` | Asset identifies Y as the up axis | ERROR | `scene.up_axis == "Y"`. Missing (`None`) or any other axis → one ERROR record. |
| `UNIT_SCALE` | One unit equals one meter, stated explicitly | ERROR | `abs(scene.meters_per_unit - 1.0) <= 1e-6`. Missing (`None`) or other value → one ERROR record naming the found value. |
| `XFORM_FROZEN` | Applicable nodes have identity rotation and unit scale | ERROR | For every `mesh`, `group` and `control` node: each scale component within `1e-4` of 1 and rotation within `1e-4` of identity. One ERROR record per offending node. |
| `GEOM_MANIFOLD` | Meshes are manifold under the selected mesh policy | ERROR / WARNING | No edge has more than 2 faces; no invalid faces; under `closed` policy, no boundary edges. Inconsistent winding → WARNING. One record per mesh per problem type, with counts. |
| `TRI_BUDGET` | Asset stays within the triangle budget | ERROR | Total triangulated count `<= 50000`. Over budget → one ERROR record with count and budget. |
| `NODE_NAMING` | Node names follow the naming convention | ERROR | Every applicable node name fully matches the regex, case-sensitively. One ERROR record per offending node. No renaming. |
| `PATH_PORTABILITY` | External references are portable | ERROR | No absolute, drive-letter or UNC reference. One ERROR record per offending reference. |
| `ASSET_LOAD` | Asset can be opened and normalized (pipeline rule, not a validator) | ERROR | Unreadable, unsupported or malformed assets produce one ERROR record and the remaining validators are skipped for that asset. |

All thresholds above are defaults in `core.config.ValidationConfig` and can be changed
per run (CLI flags), but the defaults must match this table.

## 3. CI/CD requirements

1. Prefer procedural and lightweight fixtures, each **smaller than 1 MB**.
2. Do not commit heavy binary `.fbx` or `.blend` files for routine CI testing.
3. Produce **structured JSON QC reports**.
4. Every QC record contains at least:
   - `asset_path` (relative, POSIX separators)
   - `rule_id`
   - `severity` (`INFO`, `WARNING` or `ERROR`)
   - `message`

   Records may add `node` (the scene path of the offending node) and `details`.
5. Enforce **non-zero exit codes** whenever validation fails:
   - `0`: no ERROR records (WARNING records allowed unless `--fail-on warning`)
   - `1`: at least one ERROR record (including `ASSET_LOAD`)
   - `2`: usage error (bad arguments, no assets found)
6. Unit tests are separate from DCC integration tests (`tests/unit/` vs `tests/integration/`).
7. Core validation runs **without any DCC software installed**. The core and
   validators depend only on the Python standard library. OpenUSD support needs the
   optional `usd-core` package.

## 4. Report format

```json
{
  "asset_path": "assets/props/crate.usda",
  "results": [
    {
      "asset_path": "assets/props/crate.usda",
      "rule_id": "NODE_NAMING",
      "severity": "ERROR",
      "message": "Object name does not match the required naming convention.",
      "node": "/PRP_Crate_GRP/crate"
    }
  ],
  "summary": {"passed": 6, "failed": 1, "total": 7, "errors": 1, "warnings": 0, "infos": 0}
}
```

`summary.total` is the number of checks (validators) run on the asset, `failed` is the
number of checks that produced at least one ERROR record, and `passed = total - failed`.
When several assets are validated in one run, the report is
`{"assets": [<report>, ...], "summary": {...}}` with the summary summed over assets.
