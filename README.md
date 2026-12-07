# Asset QC Pipeline

A headless Python 3.11+ pipeline that checks 3D assets before they reach a project. It
reads OpenUSD and glTF files, or live Blender scenes through an adapter, turns them into one neutral scene model, runs quality rules, writes a JSON report and
exits non-zero when an asset fails. It needs no GUI and runs the same on Windows,
Linux, Docker and GitHub Actions.

The QC rules themselves are specified in [`docs/requirements.md`](docs/requirements.md).
The design is explained in [`docs/architecture.md`](docs/architecture.md).

## Features

- **Formats:** OpenUSD (`.usd`, `.usda`, `.usdc`) and glTF 2.0 (`.gltf`, `.glb`).
- **DCC adapter:** Blender (`blender --background`).
- **Free tools only:** every dependency is free and open source (Python, `usd-core`,
  Blender, Ruff, mypy, pytest, Docker, GitHub Actions on public repositories). There is
  no Maya or Houdini support.
- **Rules:**

  | Rule ID | Checks |
  |---|---|
  | `NODE_NAMING` | `^[A-Z]{2,4}_[a-zA-Z0-9]+_(GEO\|GRP\|JNT\|CTRL)$`, case-sensitive, never renames |
  | `XFORM_FROZEN` | rotation `(0, 0, 0)` and scale `(1, 1, 1)` on mesh, group and control nodes |
  | `COORD_UP_AXIS` | asset states Y-up explicitly |
  | `UNIT_SCALE` | 1 unit = 1 meter, stated explicitly |
  | `GEOM_MANIFOLD` | no non-manifold edges or invalid faces; no holes under the `closed` policy |
  | `TRI_BUDGET` | at most 50,000 triangles per prop |
  | `PATH_PORTABILITY` | no drive letters, absolute or UNC paths in external references |

- **Reports:** JSON records with `asset_path`, `rule_id`, `severity`, `message`.
- **QC review tickets:** a management system (create, read, update, delete) for the work of
  fixing failed assets. FastAPI + SQLite, with a web page and a REST API. Run QC creates a
  ticket per failure, reopens regressions and closes what is fixed.
- **Website:** <https://onlyseeandsea.github.io/asset-qc-pipeline/>, published by CI.
  - *Lesson* (start here): a 3-minute, video-style lightboard explainer. Diagrams draw
    themselves in neon marker while captions explain them, using a tap-water analogy, with
    play/pause, a timeline and chapters.
  - *How it works:* two step-by-step modules. **Pipeline** follows a real asset from
    file to exit code; **Automation** walks through what CI does on every push.
  - *3D viewer* (`viewer.html`): every asset in 3D next to its QC results, failing parts
    tinted red, holes and non-manifold edges drawn as coloured lines.
- **Exit codes:** `0` pass, `1` QC failure, `2` usage error.
- **No DCC needed for the core:** the core, the validators and glTF loading use only the
  standard library. OpenUSD needs the optional `usd-core` package.

## Architecture overview

```
 assets (.usd/.gltf/.glb)          live DCC scenes
          |                    blender --background
          v                                v
 +--------------------------- src/dcc/ ---------------------------+
 | gltf_adapter      usd_adapter      blender_adapter             |
 +------------------------------|---------------------------------+
                                v  normalized Scene (no DCC objects)
 +--------- src/core/ ---------+     +------- src/validators/ -------+
 | scene model, config, paths, | --> | registry -> BaseValidator     |
 | pipeline, CLI (asset-qc)    | <-- | naming, transforms, geometry..|
 +--------------|--------------+     +-------------------------------+
                v
     QC JSON report + exit code (0 / 1 / 2)
```

`src/core/` and `src/validators/` never import `bpy`, `maya` or `hou`. A test
(`tests/unit/test_architecture.py`) scans every import to enforce that.

## Requirements

- Python 3.11 or newer
- Optional: `usd-core` for OpenUSD (installed with the `usd` extra)
- Optional: Blender 4.x (free) for the Blender integration test; Blender is never a pip
  dependency
- Optional: Docker

## Installation (Windows)

PowerShell, from this folder:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev,usd]"
```

If PowerShell blocks the activation script, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use `.venv\Scripts\activate.bat`
in `cmd`.

## Installation (Linux)

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev,usd]"
```

Leave out `,usd` for a smaller install without OpenUSD support. USD files then fail with
a clear `ASSET_LOAD` error that says to install the extra.

## Development commands

| Command | Purpose |
|---|---|
| `pytest -q` | all tests (DCC smoke tests are skipped when the DCC is missing) |
| `pytest -q tests/unit` | unit tests only |
| `ruff check .` | lint |
| `ruff format --check .` | formatting check (`ruff format .` to apply) |
| `mypy src` | strict type checking |
| `python tests/fixtures/generate_fixtures.py` | regenerate the committed fixtures |

## Running validators

```bash
asset-qc list-rules
asset-qc validate path/to/crate.gltf
asset-qc validate assets/props            # directories are searched recursively
asset-qc validate assets --mesh-policy open --triangle-budget 20000
asset-qc validate assets --rules NODE_NAMING,XFORM_FROZEN
asset-qc validate assets --exclude TRI_BUDGET --fail-on warning
python -m core validate assets            # same CLI without the console script
```

Try it on the bundled fixtures:

```bash
asset-qc validate tests/fixtures/assets/valid      # exit 0
asset-qc validate tests/fixtures/assets/invalid    # exit 1, one problem per file
asset-qc validate tests/fixtures/assets/usd        # needs the usd extra
```

## Generating QC JSON reports

```bash
asset-qc validate tests/fixtures/assets/invalid --output reports/qc.json
asset-qc validate tests/fixtures/assets/valid/prp_crate.gltf --json
```

Report paths are relative to the current folder (change it with `--root`) and always use
`/`. One asset produces `{"asset_path", "results", "summary"}`; several produce
`{"assets": [...], "summary": {...}}`. The format is specified in
[`docs/requirements.md`](docs/requirements.md#4-report-format).

## The website: how it works + 3D viewer

```bash
asset-qc site tests/fixtures/assets --out site
```

Open `site/index.html` and start with the **Lesson** (Play, Back/Next, the timeline, the
chapter list, or Space and the arrow keys). Then choose **Pipeline** or **Automation**, and
move through the steps with Next/Back, the step list, the flow diagram or the arrow keys.
Each step has its own link (`#pipeline/3`). The Pipeline steps show real results for one
of the assets you passed in.

Open `site/viewer.html` for the 3D viewer (an internet connection is needed once to load
three.js and the font). Pick an asset on the left; drag to orbit, scroll to zoom, and click
a result row to frame the node it refers to. Colours:

- red-tinted mesh: a node with an error; amber: a node with a warning
- red lines: non-manifold edges; amber lines: holes (boundary edges); violet lines:
  flipped winding

`asset-qc site` always exits 0 because the page is a report. Use `asset-qc validate` as
the pass/fail gate. Meshes over 300,000 triangles are listed but not drawn.

## QC review tickets (management system)

A small web app for tracking the fixes: each ticket is one QC problem on one asset, with a
status (open, in progress, fixed, won't fix), priority, assignee, description and a
history of every change.

```bash
pip install -e ".[app]"                      # FastAPI + uvicorn (free); SQLite is built in
asset-qc serve --assets tests/fixtures/assets
```

Open <http://127.0.0.1:8000>. The data is kept in `qc-tickets.db` (`--db` to change it).

- **Create:** New ticket, or **Run QC** to scan the `--assets` folder and create a ticket
  for every error or warning. **Import report** does the same from a `qc-report.json`.
- **Read:** status tabs with counts, search, priority/assignee filters and sorting.
- **Update:** edit any field in the side panel, or change status straight from the table.
- **Delete:** from the side panel, with a confirmation.
- **Linked to QC:** running QC again reopens a fixed ticket if the problem comes back
  and marks tickets fixed when QC no longer reports them. Won't-fix tickets are left alone.

REST API (also browsable at <http://127.0.0.1:8000/docs>):

| Method | Path | Does |
|---|---|---|
| GET | `/api/tickets` | list (`?status=active\|open\|in_progress\|fixed\|wont_fix&priority=&assignee=&asset=&q=&sort=`) |
| POST | `/api/tickets` | create (201) |
| GET | `/api/tickets/{id}` | read |
| PATCH | `/api/tickets/{id}` | update some fields |
| DELETE | `/api/tickets/{id}` | delete (204) |
| GET | `/api/tickets/{id}/events` | history |
| GET | `/api/stats` | counts by status and priority |
| POST | `/api/qc/run` | run QC on `--assets` and sync tickets |
| POST | `/api/qc/import` | sync tickets from a report |

The server listens on this PC only (`127.0.0.1`) unless you pass `--host 0.0.0.0`. It has
no login, so don't expose it to the internet. GitHub Pages can't host it because it needs
a server; run it locally or in Docker:

```bash
docker run --rm -p 8000:8000 -v "$PWD:/work" asset-qc serve --host 0.0.0.0 --assets tests/fixtures/assets
```

## Running headless Blender integration tests

```bash
blender --background --factory-startup --python-exit-code 1 --python tests/integration/blender_smoke.py
```

On Windows, use the full path if Blender is not on `PATH`:

```powershell
& "C:\Program Files\Blender Foundation\Blender 4.2\blender.exe" --background --factory-startup `
  --python-exit-code 1 --python tests/integration/blender_smoke.py -- --report reports/blender.json
```

To run it through pytest, point `BLENDER_EXE` at the executable (or put `blender` on
`PATH`) and run `pytest -q tests/integration`. Without Blender the test shows as skipped.

Note: a native Blender scene is Z-up, so it fails `COORD_UP_AXIS` by design. Export to
glTF or USD with Y-up conversion and validate the exported file.

## Adding a new validator

1. Add the rule to the table in `docs/requirements.md`.
2. Create `src/validators/<rule>.py` with a `BaseValidator` subclass, a unique
   `rule_id`, and the `@register` decorator.
3. Import the module in `src/validators/__init__.py`.
4. Add passing, failing and boundary tests in `tests/unit/test_<rule>.py`.
5. Run `pytest -q`, `ruff check .`, `mypy src`.

In Claude Code, the `add-validator` skill walks through all 15 steps.

```python
from core.scene import Scene
from validators.base import BaseValidator
from validators.registry import register
from validators.report import QCResult


@register
class HasMeshesValidator(BaseValidator):
    rule_id = "HAS_MESHES"
    description = "The asset contains at least one mesh."

    def validate(self, scene: Scene) -> list[QCResult]:
        if any(scene.mesh_nodes()):
            return []
        return [self.result(scene, "Asset contains no meshes.")]
```

## Running Docker

```bash
docker build -t asset-qc .
docker run --rm -v "$PWD/tests/fixtures/assets:/work/assets:ro" asset-qc validate assets/valid
docker run --rm -v "$PWD/reports:/work/reports" -v "$PWD/assets:/work/assets:ro" \
  asset-qc validate assets --output reports/qc.json
```

PowerShell uses `${PWD}` instead of `$PWD`. `--build-arg EXTRAS=` builds without
OpenUSD. The image runs as a non-root user and contains no GUI packages.

**A Blender container** is deliberately separate from this image. Blender is GPL, so it
can be downloaded in CI or baked into your own image (official Linux tarballs from
download.blender.org). Background mode needs a few X/GL client libraries (`libxi6
libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 libsm6 libgl1`) but no display or `xvfb`.

## Running GitHub Actions

Push this folder as its own repository; the workflow is `.github/workflows/ci.yml`:

1. **Static checks:** Ruff lint, Ruff format, mypy.
2. **Unit tests:** Python 3.11 and 3.12, including architecture enforcement; JUnit XML
   uploaded.
3. **QC verification:** valid fixtures must exit 0; broken fixtures must exit 1 and every
   one must fail. Reports uploaded as the `qc-reports` artifact.
4. **Docker:** builds the image and validates the fixtures inside it.
5. **QC review tickets app:** starts the server and clicks through Run QC, create, edit,
   filter, inline status change, delete and import in headless Chromium.
6. **Website:** builds the walkthrough and the 3D viewer, opens both in headless Chromium
   (steps through every module step, clicks every asset; fails on any JavaScript error or
   an asset that draws nothing), uploads screenshots as the `site-screenshots` artifact, and on `main` publishes it to GitHub Pages. In the
   repository settings, Pages must use **GitHub Actions** as its source.
7. **Blender integration (optional):** run the workflow manually with "Run the headless
   Blender integration job" ticked, or set the repository variable
   `RUN_BLENDER_TESTS=true`. Blender is downloaded once and cached.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `OpenUSD support needs the optional usd-core package` | `pip install -e ".[usd]"` |
| `asset-qc: command not found` | activate the virtual environment, or use `python -m core` |
| `ModuleNotFoundError: core` in pytest | run pytest from the project folder (it reads `pyproject.toml`) |
| Blender run exits 0 even though the script failed | add `--python-exit-code 1` (use `dcc.runner.build_blender_command`) |
| Blender: `libXi.so.6: cannot open shared object file` | install the libraries listed under Docker |
| Blender integration test shows as skipped | set `BLENDER_EXE` or put `blender` on `PATH` |
| Every glTF seam reported as a boundary | not expected: welding handles seams; check the positions really coincide |
| Claude Code hook prints "Ruff is not installed" | start Claude Code from the activated venv |
| Hook does nothing on Linux | the hook calls `python`; install `python-is-python3` or edit `.claude/settings.json` |

For CI failures, the `debug-headless-ci` skill in `.claude/skills/` has a step-by-step
procedure.
