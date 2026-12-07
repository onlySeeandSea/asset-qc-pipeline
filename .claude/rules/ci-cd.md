---
paths:
  - ".github/workflows/**"
  - "Dockerfile*"
---

# CI/CD rules

1. Use containerized headless execution where practical (`Dockerfile` for the core
   pipeline; DCC jobs run on runners or images that already contain the DCC).
2. Use `xvfb-run` only where a DCC dependency requires a virtual framebuffer. Blender in
   `--background` mode does not need one; add `xvfb-run -a` only for a tool that fails
   with a display error.
3. Cache pip packages (`actions/setup-python` with `cache: pip` keyed on `pyproject.toml`).
4. Cache DCC binaries or installation layers only where licensing and distribution
   permit. Blender (GPL) may be cached. Use free tools only: no paid DCC software in CI.
5. Fail builds when validators return non-zero exit codes. Never use
   `continue-on-error: true`, `|| true` or `set +e` around a validator run, except to
   capture an expected failure that is then asserted explicitly.
6. Keep test fixtures below 1 MB each.
7. Separate core testing from optional DCC integration testing (separate jobs; DCC jobs
   are opt-in and never required for the core jobs to pass).
8. Never require a GUI session.
9. Publish QC JSON reports as workflow artifacts (`if: always()` so failing reports are
   kept).
10. Avoid exposing secrets in logs: pass secrets through `env:`, never `echo` them, and
    never print credentials or tokens.
