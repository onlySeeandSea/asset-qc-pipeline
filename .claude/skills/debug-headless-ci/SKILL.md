---
name: debug-headless-ci
description: Use this skill whenever a headless Blender, Docker, or GitHub Actions pipeline fails or produces unexpected validation results.
---

# Debug a headless CI failure

1. **Identify the failing CI stage.** In `.github/workflows/ci.yml` the jobs are
   `static-checks`, `unit-tests`, `qc-verification`, `docker`, `blender-integration`.
   Note the failing step and the first error line, not the last.
2. **Separate Python environment failures from DCC execution failures.**
   `ModuleNotFoundError`, resolver conflicts and wrong Python versions are environment
   problems. Crashes, missing libraries (`libX...so`) and non-zero exits from `blender`
   are DCC problems.
3. **Inspect environment variables affecting DCC execution:** `BLENDER_EXE`,
   `PYTHONPATH`, `BLENDER_USER_SCRIPTS`, `PXR_PLUGINPATH_NAME`, `DISPLAY`. Never print
   secrets.
4. **Verify the Blender executable path.** `dcc.runner.find_executable` resolves the env var
   first, then `PATH`. Run `<exe> --version` (Blender) in the same step.
5. **Verify headless execution flags.** Commands must come from `dcc.runner`
   (`build_blender_command`).
6. **Confirm Blender uses `--background` and `--python-exit-code 1`.** Without
   `--python-exit-code 1` a Python exception still exits `0` and CI passes silently.
7. **Reproduce the failure locally without opening a GUI**, using the exact command from
   the log, for example
   `blender --background --factory-startup --python-exit-code 1 --python tests/integration/blender_smoke.py`.
8. **Inspect standard output and error logs.** Blender prints Python tracebacks to stdout;
   the smoke scripts print `[smoke]` lines and the JSON report.
9. **Check the actual process exit code** (`echo $?` / `$LASTEXITCODE`). `0` pass,
   `1` QC error or script exception, `2` usage error; other values are crashes.
10. **Verify whether the failure originates from a validator, adapter, or environment.**
    Run the same asset through `asset-qc validate` outside the DCC. Same failure: a
    validator or the asset. Passes outside: the adapter or the DCC environment.
11. **Reproduce with lightweight fixtures** from `tests/fixtures/` or a procedural scene,
    never a production asset.
12. **Implement the fix** in the layer that owns the problem (validator, adapter, workflow).
13. **Run relevant tests and type checks:** `pytest -q`, `ruff check .`, `mypy src`.
14. **Confirm that CI correctly fails when validation fails.** The `qc-verification` job
    asserts that the invalid fixtures exit `1`; keep that assertion passing.
