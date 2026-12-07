"""Build the static QC site: a walkthrough page, a 3D viewer and the JSON report.

``index.html`` explains how the system works in two step-by-step modules: the
pipeline (traced with a real asset from this run) and the automation (CI on every
push). ``viewer.html`` embeds every asset's normalized geometry (from the same adapters the
validators use), its QC results, and the exact problem edges found by the manifold
analysis, then renders them in the browser with three.js. Because it uses the
normalized scene, glTF and OpenUSD assets display the same way.

Building the site is a report, not a gate: it exits 0 even when assets fail QC.
The pass/fail gate is ``asset-qc validate``.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any

from core import __version__
from core.config import ValidationConfig
from core.errors import AdapterError
from core.mathutil import rotation_angle_degrees
from core.paths import discover_assets, report_path
from core.pipeline import exit_code, load_failure_report, validate_scene
from core.scene import Scene
from validators import QCReport, Severity, default_registry
from validators.geometry import analyze_mesh
from validators.report import reports_to_dict, write_json_report

MAX_VIEWER_TRIANGLES = 300_000  # per mesh; larger meshes are listed but not drawn
DATA_PLACEHOLDER = "/*__QC_DATA__*/null"


def _flat_edges(edges: list[tuple[int, int]]) -> list[int]:
    return [index for edge in edges for index in edge]


def scene_payload(scene: Scene, config: ValidationConfig) -> dict[str, Any]:
    """Geometry and transforms the viewer needs, as plain JSON-ready values."""
    nodes: list[dict[str, Any]] = []
    for node in scene.nodes:
        entry: dict[str, Any] = {
            "path": node.path,
            "name": node.name,
            "kind": node.kind.value,
            "t": [round(v, 6) for v in node.translation],
            "r": [round(v, 6) for v in node.rotation],  # (w, x, y, z)
            "s": [round(v, 6) for v in node.scale],
        }
        mesh = node.mesh
        if mesh is not None:
            entry["triangles"] = mesh.triangle_count
            if mesh.triangle_count > MAX_VIEWER_TRIANGLES:
                entry["skipped"] = True
            else:
                count = len(mesh.points)
                tris = [
                    index
                    for face in mesh.faces
                    if len(face) >= 3 and all(0 <= i < count for i in face)
                    for k in range(1, len(face) - 1)
                    for index in (face[0], face[k], face[k + 1])
                ]
                topo = analyze_mesh(mesh, config.weld_tolerance)
                entry["points"] = [round(c, 6) for p in mesh.points for c in p]
                entry["indices"] = tris
                entry["edges"] = {
                    "boundary": _flat_edges(topo.boundary_edges),
                    "nonManifold": _flat_edges(topo.non_manifold_edges),
                    "winding": _flat_edges(topo.inconsistent_edges),
                }
        nodes.append(entry)
    return {
        "format": scene.source_format,
        "upAxis": scene.up_axis,
        "metersPerUnit": scene.meters_per_unit,
        "triangles": scene.triangle_count,
        "nodes": nodes,
    }


EXAMPLE_PREFERENCE = ("open_mesh.gltf", "bad_names.gltf", "unfrozen_transforms.gltf")


def _pick_example(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    """A failing asset that loaded makes the clearest walkthrough example."""
    loaded = [e for e in entries if e["scene_obj"] is not None]
    for name in EXAMPLE_PREFERENCE:
        for entry in loaded:
            if entry["path"].endswith("/" + name) or entry["path"] == name:
                return entry
    failing = [e for e in loaded if e["report_obj"].failed_checks]
    candidates = failing or loaded or entries
    return candidates[0] if candidates else None


def explainer_payload(
    entries: list[dict[str, Any]], config: ValidationConfig, loader_names: dict[str, str]
) -> dict[str, Any]:
    """Data for the walkthrough page: real results from this run, one asset traced."""
    reports: list[QCReport] = [e["report_obj"] for e in entries]
    example = _pick_example(entries)
    trace: dict[str, Any] | None = None
    if example is not None:
        report: QCReport = example["report_obj"]
        scene: Scene | None = example["scene_obj"]
        failed = set(report.failed_checks)
        checks = []
        for rule_id in report.checks:
            records = [r for r in report.results if r.rule_id == rule_id]
            checks.append(
                {
                    "id": rule_id,
                    "status": "fail" if rule_id in failed else ("warn" if records else "pass"),
                    "messages": [r.message for r in records][:3],
                }
            )
        trace = {
            "path": example["path"],
            "loader": loader_names.get(Path(example["path"]).suffix.lower(), "unknown"),
            "scene": None
            if scene is None
            else {
                "format": scene.source_format,
                "upAxis": scene.up_axis,
                "metersPerUnit": scene.meters_per_unit,
                "triangles": scene.triangle_count,
                "nodes": [
                    {
                        "path": n.path,
                        "kind": n.kind.value,
                        "rotation": round(rotation_angle_degrees(n.rotation), 3),
                        "scale": [round(v, 4) for v in n.scale],
                        "triangles": n.mesh.triangle_count if n.mesh else None,
                    }
                    for n in scene.nodes
                ],
            },
            "checks": checks,
            "report": report.to_dict(),
            "exit": exit_code([report]),
        }
    repo = os.environ.get("GITHUB_REPOSITORY")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    run_id = os.environ.get("GITHUB_RUN_ID")
    sha = os.environ.get("GITHUB_SHA", "")
    return {
        "generated": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "version": __version__,
        "build": {
            "repo": repo,
            "commit": sha[:7] or None,
            "runUrl": f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else None,
            "repoUrl": f"{server}/{repo}" if repo else None,
        },
        "meshPolicy": config.mesh_policy.value,
        "triangleBudget": config.triangle_budget,
        "rules": [
            {"id": rule_id, "description": default_registry.get(rule_id).description}
            for rule_id in default_registry.rule_ids
        ],
        "assets": [
            {
                "path": e["path"],
                "status": e["status"],
                "errors": e["report_obj"].count(Severity.ERROR),
            }
            for e in entries
        ],
        "exitAll": exit_code(reports) if reports else None,
        "trace": trace,
    }


def _render(template_name: str, data: dict[str, Any]) -> bytes:
    template = resources.files("core").joinpath(template_name).read_text("utf-8")
    if DATA_PLACEHOLDER not in template:
        raise RuntimeError(f"{template_name} is missing the data placeholder")
    return template.replace(DATA_PLACEHOLDER, _embed(data)).encode("utf-8")


def _status(report: QCReport) -> str:
    if report.failed_checks:
        return "fail"
    return "warn" if report.count(Severity.WARNING) else "pass"


def _embed(data: dict[str, Any]) -> str:
    # Escape '<' so asset names can never close the <script> element.
    return json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")


def build_site(
    inputs: Sequence[Path],
    out_dir: Path,
    *,
    root: Path,
    config: ValidationConfig | None = None,
) -> list[QCReport]:
    """Validate ``inputs``; write ``index.html``, ``viewer.html`` and ``qc-report.json``."""
    from dcc.formats import default_loader_registry  # composition root wiring

    config = config or ValidationConfig()
    validators = default_registry.create(config)
    loaders = default_loader_registry()
    reports: list[QCReport] = []
    assets: list[dict[str, Any]] = []

    entries: list[dict[str, Any]] = []
    for path in discover_assets(inputs, loaders.extensions):
        asset_path = report_path(path, root)
        scene: Scene | None = None
        try:
            scene = loaders.load(path, asset_path)
            report = validate_scene(scene, validators)
        except AdapterError as exc:
            report = load_failure_report(asset_path, str(exc))
        except OSError as exc:
            report = load_failure_report(asset_path, f"Could not read asset: {exc.strerror}")
        reports.append(report)
        status = _status(report)
        entries.append(
            {"path": asset_path, "status": status, "report_obj": report, "scene_obj": scene}
        )
        assets.append(
            {
                "path": asset_path,
                "status": status,
                "report": report.to_dict(),
                "scene": scene_payload(scene, config) if scene is not None else None,
            }
        )

    viewer_data = {
        "generated": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "version": __version__,
        "meshPolicy": config.mesh_policy.value,
        "triangleBudget": config.triangle_budget,
        "rules": [
            {"id": rule_id, "description": default_registry.get(rule_id).description}
            for rule_id in default_registry.rule_ids
        ],
        "assets": assets,
    }
    loader_names = {
        ".gltf": "glTF adapter (dcc/gltf_adapter.py)",
        ".glb": "glTF adapter (dcc/gltf_adapter.py)",
        ".usd": "OpenUSD adapter (dcc/usd_adapter.py)",
        ".usda": "OpenUSD adapter (dcc/usd_adapter.py)",
        ".usdc": "OpenUSD adapter (dcc/usd_adapter.py)",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "viewer.html").write_bytes(_render("viewer_template.html", viewer_data))
    (out_dir / "index.html").write_bytes(
        _render("explainer_template.html", explainer_payload(entries, config, loader_names))
    )
    if reports:
        write_json_report(reports_to_dict(reports), out_dir / "qc-report.json")
    return reports
