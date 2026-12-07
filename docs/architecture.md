# Architecture

The pipeline has one rule: **the QC engine knows nothing about DCC applications.**
Everything Blender- or OpenUSD-specific is converted into one plain
scene model at the edge, in an adapter. Validators only ever see that model.

## Diagram: context loading and runtime validation

```mermaid
flowchart TB
    subgraph DEV["Development time: context loading"]
        direction TB
        Developer([Developer])
        Claude[Claude Code]
        ClaudeMd["CLAUDE.md<br/>always loaded"]
        Rules[".claude/rules/<br/>dcc-adapters.md → src/dcc/**<br/>ci-cd.md → workflows, Dockerfile"]
        Skills[".claude/skills/<br/>add-validator<br/>debug-headless-ci"]
        Req["docs/requirements.md<br/>authoritative QC spec"]
        Hook["PostToolUse hook<br/>ruff check --fix on edited .py"]
        Developer -->|asks| Claude
        ClaudeMd --> Claude
        Rules -->|loaded when matching files are touched| Claude
        Skills -->|loaded when the task matches| Claude
        Req -->|read before validator work| Claude
        Claude -->|Edit / Write| Hook
    end

    subgraph RUN["Runtime: asset validation"]
        direction TB
        Assets[("OpenUSD .usd/.usda/.usdc<br/>glTF .gltf/.glb")]
        DCC[("Blender<br/>live scenes")]
        subgraph ADAPT["src/dcc/ adapters"]
            Gltf[gltf_adapter<br/>stdlib]
            Usd[usd_adapter<br/>pxr / usd-core]
            Bl[blender_adapter<br/>bpy.data]
            Runner[runner<br/>blender --background --python-exit-code 1]
        end
        subgraph CORE["src/core/"]
            Scene["Scene model<br/>nodes · meshes · up axis · units"]
            Pipeline["pipeline + CLI<br/>asset-qc validate"]
        end
        subgraph VAL["src/validators/"]
            Registry["registry + BaseValidator"]
            Rulesets["NODE_NAMING · XFORM_FROZEN<br/>COORD_UP_AXIS · UNIT_SCALE<br/>GEOM_MANIFOLD · TRI_BUDGET<br/>PATH_PORTABILITY"]
        end
        Report[["QC JSON report<br/>asset_path · rule_id · severity · message"]]
        Exit{{"exit code<br/>0 pass · 1 QC fail · 2 usage"}}
        Assets --> Gltf & Usd
        DCC --> Runner --> Bl
        Gltf & Usd & Bl -->|normalize| Scene
        Scene --> Pipeline --> Registry --> Rulesets
        Rulesets -->|QCResult records| Pipeline
        Pipeline --> Report
        Pipeline --> Exit
        Viewer[["3D QC viewer<br/>index.html + three.js"]]
        Pipeline -->|asset-qc site| Viewer
        Tickets[("QC review tickets<br/>FastAPI + SQLite")]
        Report -->|Run QC / import| Tickets
    end

    subgraph QA["Quality gates"]
        direction LR
        Pytest[pytest<br/>unit + architecture + DCC smoke]
        Ruff[Ruff<br/>lint + format]
        Mypy[mypy --strict]
        Docker[Docker<br/>core image]
        GHA[GitHub Actions<br/>ci.yml]
    end

    Claude -.->|implements & verifies| RUN
    Req -.->|thresholds| Rulesets
    GHA --> Ruff & Mypy & Pytest & Docker
    GHA -->|runs asset-qc on fixtures| Pipeline
    Exit -->|non-zero fails the job| GHA
    Report -->|uploaded as artifact| GHA
    GHA -->|publishes| Pages[(GitHub Pages)]
    Viewer -.-> Pages
```

## Components and boundaries

### Core (`src/core/`)

| Module | Responsibility |
|---|---|
| `scene.py` | `Scene`, `SceneNode`, `Mesh`, `NodeKind`: immutable, DCC-free scene model |
| `mathutil.py` | Quaternions, Euler conversion (any rotate order), basis decomposition |
| `config.py` | `ValidationConfig` thresholds; defaults mirror `docs/requirements.md` |
| `paths.py` | Relative POSIX report paths, asset discovery, portability check |
| `loaders.py` | `LoaderRegistry`: extension → adapter function |
| `pipeline.py` | Run validators, catch validator crashes as ERROR records, exit codes |
| `cli.py` | `asset-qc` entry point and composition root |
| `site.py` | Builds the website: `index.html` walkthrough (`explainer_template.html`) and `viewer.html` 3D viewer (`viewer_template.html`) |
| `errors.py` | `UsageError`, `AdapterError`, `UnsupportedFormatError` |

Allowed imports: the standard library, `core.*`, `validators.*`. The CLI additionally
imports `dcc.formats` (glTF/USD loaders), which never touches a DCC API.
**Forbidden:** `bpy`, `maya`, `hou`, PySide, and the Blender adapter. (Only free tools
are used, so there are no Maya or Houdini adapters; the `maya`/`hou` ban stays as a guard.)

### Validators (`src/validators/`)

- `base.py`: `BaseValidator` (unique `rule_id`, `validate(scene) -> list[QCResult]`).
- `registry.py`: `ValidatorRegistry`, `default_registry` and the `@register` decorator.
  The pipeline asks the registry for instances, so adding a rule never changes the
  pipeline.
- `report.py`: `Severity`, `QCResult`, `QCReport`, JSON serialization.
- One module per rule: `naming.py`, `transforms.py`, `coordinate_system.py`,
  `geometry.py`, `triangle_count.py`, `paths.py`.

Validators are pure functions of a `Scene` plus `ValidationConfig`. They never import
`dcc` and never see a DCC object, which is why they can be unit-tested in milliseconds.

### DCC adapters (`src/dcc/`)

| Adapter | Runs in | Notes |
|---|---|---|
| `gltf_adapter.py` | any Python | stdlib parser for `.gltf` (embedded or external buffers) and `.glb`; Y-up/meters by spec |
| `usd_adapter.py` | Python with `pxr` | reports `upAxis`/`metersPerUnit` only when authored |
| `blender_adapter.py` | `blender --background` | `bpy.data` + evaluated meshes, `to_mesh_clear()` in `finally` |
| `runner.py` | any Python | builds headless Blender command lines, finds Blender, runs it |

DCC modules are imported **inside functions**, so `import dcc.blender_adapter` works on a
machine without Blender. Adapters raise `AdapterError`; the pipeline turns that into an
`ASSET_LOAD` record.

### QC reporting

Every record carries `asset_path`, `rule_id`, `severity`, `message`, and optionally
`node` and `details`. A run on one asset writes that asset's report; a run on several
writes `{"assets": [...], "summary": {...}}`. Exit code: `0` no errors, `1` any ERROR
(or any WARNING with `--fail-on warning`), `2` usage error.

### QC review tickets (`src/tracker/`)

A CRUD management app for the fix work. `store.py` keeps tickets and their change history
in SQLite (standard library) and syncs QC reports into tickets: a new failure creates a
ticket, a returning failure reopens a fixed one, and a failure that disappears closes its
ticket. Problems are matched by a fingerprint of asset, rule, node and message shape
(numbers ignored). `api.py` is a FastAPI app over the store (REST API plus the page in
`static/index.html`); `asset-qc serve` runs it with uvicorn. The tracker depends on core
and validators, never the other way round, and never imports a DCC API.

### Website (walkthrough + 3D viewer)

`index.html` starts with a video-style **Lesson**: nine chapters of hand-drawn SVG
diagrams that animate on a dark lightboard with captions, a timeline and chapter list,
explained through a tap-water analogy and using this build's real results. It then
explains the system in two step-by-step modules. **Pipeline** traces one
real asset from this run through discovery, adapter, scene, validators, report and exit
code. **Automation** walks through the CI jobs. Each step is linkable (`#pipeline/3`).

`asset-qc site` runs the same adapters and validators as `validate`, then writes
`viewer.html` with everything embedded as JSON: node transforms, triangulated geometry,
the boundary / non-manifold / winding edges from `validators.geometry.analyze_mesh`, and
each asset's report. Because it uses the normalized scene, glTF and OpenUSD assets render
identically. The browser draws it with three.js (loaded from jsDelivr) and highlights
the nodes named in the results. `tests/integration/site_smoke.py` checks the page in
headless Chromium; CI publishes it to GitHub Pages.

### Test infrastructure (`tests/`)

- `tests/unit/`: validators, registry, report, CLI exit codes (in-process and as a real
  subprocess), glTF and USD adapters, transform math, runner, a fake-`bpy` adapter test,
  Claude Code hook behaviour, fixture policy, and **architecture enforcement**
  (`test_architecture.py`, AST scan of every import, including function-level ones).
- `tests/integration/`: `blender_smoke.py` runs inside Blender; `test_dcc_smoke.py`
  wraps it and skips when Blender is missing.
- `tests/fixtures/`: `gltf_builder.py` (procedural geometry + glTF writer),
  `generate_fixtures.py`, and the committed fixtures (each a few KB).
  `test_fixtures.py` fails if a committed fixture drifts from the generator or exceeds 1 MB.

### GitHub Actions (`.github/workflows/ci.yml`)

`static-checks` → `unit-tests` (Python 3.11 and 3.12) → `qc-verification` and `docker`
in parallel. `qc-verification` requires the valid fixtures to exit `0` **and** the
broken fixtures to exit `1` with every asset failing, so a validator that silently stops
detecting problems breaks CI. `blender-integration` is opt-in (manual dispatch or the
`RUN_BLENDER_TESTS` repository variable). Reports are uploaded as artifacts.

### Claude Code project instructions, rules and skills

| File | Loaded | Purpose |
|---|---|---|
| `CLAUDE.md` | every session | overview, commands, the 15 engineering rules |
| `.claude/rules/dcc-adapters.md` | when `src/dcc/**/*.py` is involved | headless adapter rules |
| `.claude/rules/ci-cd.md` | when workflows or `Dockerfile*` are involved | CI rules |
| `.claude/skills/add-validator/` | when adding or changing a validator | 15-step workflow |
| `.claude/skills/debug-headless-ci/` | when a headless/CI run fails | 14-step troubleshooting |
| `.claude/settings.json` + `hooks/ruff_post_edit.py` | after every Edit/Write | `ruff check --fix` on the edited `.py` file only |

## Design decisions

- **Zero runtime dependencies for the core.** glTF is JSON plus little-endian binary,
  so the standard library reads it reliably; `pygltflib` would add a dependency without
  removing code that matters. Manifold and triangle checks are edge counting, which is
  fast enough in pure Python at a 50k-triangle budget, so `numpy`/`trimesh` are not needed.
- **OpenUSD via `usd-core`** (Pixar's official wheels), optional, because it is large
  and only needed for USD assets.
- **Quaternions in the scene model**, so frozen-transform checks don't depend on each
  DCC's Euler rotate order.
- **Welding before topology analysis**, so UV-seam splits in glTF are not reported as holes.
- **Adapters report facts, never defaults.** Unauthored USD metadata becomes `None`,
  which fails the explicitness rules instead of being silently assumed.
