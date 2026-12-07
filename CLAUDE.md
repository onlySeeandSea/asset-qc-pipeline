# CLAUDE.md

## Project overview

Headless Python 3.11+ 3D asset automation pipeline. It loads OpenUSD (`.usd`, `.usda`,
`.usdc`) and glTF (`.gltf`, `.glb`) assets, or live Blender scenes through an adapter, normalizes them into one scene model, runs QC validators and writes
structured JSON reports with pass/fail exit codes. It runs in CI and Docker without a GUI.

`docs/requirements.md` is the authoritative QC specification. Read it before changing
any validator, threshold, report field or exit code.

## Layout

- `src/core/` – scene model, config, path resolution, loader registry, pipeline, CLI
  (`asset-qc`), `site.py` + `explainer_template.html` / `viewer_template.html` (website). Standard library only;
  the page loads three.js from a CDN in the browser.
- `src/validators/` – `BaseValidator`, registry, report types and one module per rule.
  Standard library only. Operates on `core.scene.Scene`, never on DCC objects.
- `src/dcc/` – adapters. `gltf_adapter.py` (stdlib), `usd_adapter.py` (`pxr`, optional),
  `blender_adapter.py` (`bpy`), `runner.py` (builds headless Blender command lines, no
  DCC imports). Free tools only: no Maya or Houdini support.
- `src/tracker/` – QC review tickets: a CRUD management app. `store.py` (stdlib SQLite,
  tickets + history + QC sync), `api.py` (FastAPI, `app` extra), `static/index.html` (UI).
- `tests/unit/` – fast tests, no DCC software. `tests/integration/` – DCC smoke scripts
  plus pytest wrappers that skip when the DCC executable is missing.
- `tests/fixtures/` – procedural fixture generator and small committed fixtures (< 1 MB).

## Development commands

```bash
pip install -e ".[dev]"          # add ,usd for OpenUSD support
pytest -q                        # unit tests (+ DCC wrappers, skipped if no DCC)
ruff check .                     # lint
ruff format --check .            # formatting
mypy src                         # type checking
asset-qc validate tests/fixtures/assets/valid --output reports/qc.json
asset-qc site tests/fixtures/assets --out site   # website: index.html walkthrough, viewer.html 3D
asset-qc serve --assets tests/fixtures/assets    # tickets app on http://127.0.0.1:8000 (needs .[app])
python tests/fixtures/generate_fixtures.py   # regenerate committed fixtures
```

Blender headless integration:

```bash
blender --background --factory-startup --python-exit-code 1 --python tests/integration/blender_smoke.py
```

## Universal engineering rules

1. Never import `bpy`, `maya`, or `hou` inside `src/core/` or `src/validators/`.
   `tests/unit/test_architecture.py` enforces this with AST inspection.
2. Never depend on GUI or viewport interactions in headless automation.
3. Avoid unguarded `bpy.ops` calls.
4. Prefer Blender's `bpy.data` API.
5. Never use PySide widgets in headless automation.
6. Use relative asset paths and asset resolvers.
7. Never hardcode local drive letters or machine-specific absolute paths.
8. Always verify implementation against `docs/requirements.md`.
9. Keep validators independent of DCC applications.
10. Use lightweight test fixtures (procedural, each < 1 MB, no `.blend`/`.fbx`).
11. Generate structured JSON QC reports (`asset_path`, `rule_id`, `severity`, `message`).
12. Ensure validator failures return non-zero exit codes (0 pass, 1 QC error, 2 usage).
13. Use `try...finally` for DCC scene and stage cleanup.
14. Keep application dependencies isolated (DCC APIs are never pip dependencies).
15. Run appropriate tests, Ruff, and mypy before considering work complete.

## Conventions

- Validators: subclass `validators.base.BaseValidator`, set a unique `rule_id`,
  decorate with `@register`, add the module to `validators/__init__.py`. Use the
  `add-validator` skill.
- Thresholds live in `core.config.ValidationConfig`; defaults must match the
  requirements table.
- Rotations are stored as quaternions `(w, x, y, z)`; scales as `(x, y, z)`.
- Report `asset_path` values are relative POSIX paths (`core.paths.report_path`).
- Adapters import DCC modules inside functions so the package imports without them.
- Headless runs failing in CI: use the `debug-headless-ci` skill.
- Scoped rules: `.claude/rules/dcc-adapters.md` (adapters), `.claude/rules/ci-cd.md`
  (workflows, Dockerfile).
- A PostToolUse hook runs `ruff check --fix` on each Python file Claude edits.
