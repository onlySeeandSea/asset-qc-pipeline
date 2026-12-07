---
name: add-validator
description: Use this skill whenever implementing, extending, registering, or testing a new 3D asset quality validator in the pipeline.
---

# Add a validator

Follow every step in order. Do not skip the verification steps.

1. **Read `docs/requirements.md`.** It is the authoritative specification.
2. **Identify the requirement and its acceptance criteria.** Find (or add, deliberately)
   the row in the requirements table: rule ID, severity, threshold, what counts as one
   record. If the requirement is missing, add it to the document first.
3. **Inspect `BaseValidator` and the validator registry.** Read
   `src/validators/base.py` (`BaseValidator`, `rule_id`, `validate`, `result`) and
   `src/validators/registry.py` (`register`, `default_registry`).
4. **Create the validator under `src/validators/`**, one module per rule, e.g.
   `src/validators/uv_sets.py`.
5. **Subclass `BaseValidator`.** Set a unique upper-case `rule_id` and a one-line
   `description`. Read thresholds from `self.config` (`core.config.ValidationConfig`);
   add a new config field with a default that matches the requirements table.
6. **Operate on normalized scene data or USD data, not raw DCC objects.** Use
   `core.scene.Scene`, `SceneNode`, `Mesh`. Never import `bpy`, `maya` or `hou`
   (the architecture test fails if you do). If the rule needs data the scene model does
   not carry, extend the model and every adapter that fills it.
7. **Register the validator.** Decorate the class with `@register` and import the module
   in `src/validators/__init__.py` so registration runs.
8. **Add lightweight procedural fixtures under 1 MB.** Prefer building scenes in the test
   with helpers from `tests/helpers.py`. For file fixtures, extend
   `tests/fixtures/generate_fixtures.py` and regenerate; never commit `.blend` or `.fbx`.
9. **Add unit tests covering valid and invalid assets** in
   `tests/unit/test_<module>.py`: at least one passing scene, one failing scene, and the
   boundary value (exactly at the threshold).
10. **Verify the JSON QC output.** Run
    `asset-qc validate <fixture> --output reports/qc.json` and check every new record
    has `asset_path`, `rule_id`, `severity`, `message`.
11. **Verify exit code enforcement.** A fixture that violates the rule must make
    `asset-qc validate` exit `1`; a clean one must exit `0`. Add a CLI test if the rule
    adds a new kind of failure.
12. **Run `pytest`.**
13. **Run `ruff check .`** (and `ruff format --check .`).
14. **Run `mypy src`.**
15. **Confirm compliance with `docs/requirements.md`**: rule ID, severity, threshold and
    record granularity match the table exactly. Update `README.md` if the rule list
    changed.
