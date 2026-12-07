"""Build the static 3D QC viewer: one self-contained ``index.html`` plus the JSON report.

The page embeds every asset's normalized geometry (from the same adapters the
validators use), its QC results, and the exact problem edges found by the manifold
analysis, then renders them in the browser with three.js. Because it uses the
normalized scene, glTF and OpenUSD assets display the same way.

Building the site is a report, not a gate: it exits 0 even when assets fail QC.
The pass/fail gate is ``asset-qc validate``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any

from core import __version__
from core.config import ValidationConfig
from core.errors import AdapterError
from core.paths import discover_assets, report_path
from core.pipeline import load_failure_report, validate_scene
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
    """Validate ``inputs`` and write ``index.html`` and ``qc-report.json`` to ``out_dir``."""
    from dcc.formats import default_loader_registry  # composition root wiring

    config = config or ValidationConfig()
    validators = default_registry.create(config)
    loaders = default_loader_registry()
    reports: list[QCReport] = []
    assets: list[dict[str, Any]] = []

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
        assets.append(
            {
                "path": asset_path,
                "status": _status(report),
                "report": report.to_dict(),
                "scene": scene_payload(scene, config) if scene is not None else None,
            }
        )

    data = {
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
    template = resources.files("core").joinpath("site_template.html").read_text("utf-8")
    if DATA_PLACEHOLDER not in template:
        raise RuntimeError("site_template.html is missing the data placeholder")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_bytes(
        template.replace(DATA_PLACEHOLDER, _embed(data)).encode("utf-8")
    )
    if reports:
        write_json_report(reports_to_dict(reports), out_dir / "qc-report.json")
    return reports
