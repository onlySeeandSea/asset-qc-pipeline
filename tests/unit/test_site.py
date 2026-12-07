"""The site builder (core.site): walkthrough page, 3D viewer and the ``asset-qc site`` command."""

import json
import re
from pathlib import Path

from core.cli import main
from core.site import build_site
from tests.fixtures.gltf_builder import prop_asset

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "assets"


def embedded_data(index: Path) -> dict:
    html = index.read_text(encoding="utf-8")
    match = re.search(r'<script id="qc-data" type="application/json">(.*?)</script>', html, re.S)
    assert match, "QC data not embedded"
    return json.loads(match.group(1))


def by_name(data: dict) -> dict:
    return {Path(a["path"]).name: a for a in data["assets"]}


def test_site_contains_every_asset_with_status(tmp_path: Path) -> None:
    reports = build_site([FIXTURES / "valid", FIXTURES / "invalid"], tmp_path, root=ROOT)
    assert len(reports) == 7
    data = embedded_data(tmp_path / "viewer.html")
    assets = by_name(data)
    assert assets["prp_crate.gltf"]["status"] == "pass"
    assert assets["bad_names.gltf"]["status"] == "fail"
    assert {r["id"] for r in data["rules"]} >= {"NODE_NAMING", "TRI_BUDGET"}
    assert (tmp_path / "qc-report.json").is_file()


def test_geometry_and_transforms_are_embedded(tmp_path: Path) -> None:
    build_site([FIXTURES / "valid" / "prp_crate.gltf"], tmp_path, root=ROOT)
    (asset,) = embedded_data(tmp_path / "viewer.html")["assets"]
    group, geo = asset["scene"]["nodes"]
    assert group["t"] == [0.0, 0.5, 0.0] and group["r"] == [1.0, 0.0, 0.0, 0.0]
    assert len(geo["points"]) == 24 * 3
    assert len(geo["indices"]) == 12 * 3
    assert geo["edges"] == {"boundary": [], "nonManifold": [], "winding": []}


def test_problem_edges_are_exported(tmp_path: Path) -> None:
    build_site([FIXTURES / "invalid"], tmp_path, root=ROOT)
    assets = by_name(embedded_data(tmp_path / "viewer.html"))
    open_edges = assets["open_mesh.gltf"]["scene"]["nodes"][1]["edges"]
    assert len(open_edges["boundary"]) == 4 * 2
    fin = assets["non_manifold.gltf"]["scene"]["nodes"][1]["edges"]
    assert fin["nonManifold"] == [0, 1]


def test_unloadable_asset_has_no_scene(tmp_path: Path) -> None:
    broken = tmp_path / "in" / "broken.gltf"
    broken.parent.mkdir()
    broken.write_text("{ nope", encoding="utf-8")
    build_site([broken], tmp_path / "out", root=tmp_path)
    (asset,) = embedded_data(tmp_path / "out" / "viewer.html")["assets"]
    assert asset["scene"] is None
    assert asset["report"]["results"][0]["rule_id"] == "ASSET_LOAD"


def test_names_cannot_break_out_of_the_script_tag(tmp_path: Path) -> None:
    builder, roots = prop_asset(mesh_name="</script><script>alert(1)</script>")
    asset = builder.write_gltf(tmp_path / "in" / "evil.gltf", roots)
    build_site([asset], tmp_path / "out", root=tmp_path)
    html = (tmp_path / "out" / "viewer.html").read_text(encoding="utf-8")
    assert "<script>alert(1)" not in html
    names = [
        n["name"]
        for n in embedded_data(tmp_path / "out" / "viewer.html")["assets"][0]["scene"]["nodes"]
    ]
    assert "</script><script>alert(1)</script>" in names


def test_site_command_exits_zero_even_when_assets_fail(tmp_path: Path) -> None:
    out = tmp_path / "site"
    assert main(["site", str(FIXTURES / "invalid"), "--out", str(out)]) == 0
    assert (out / "index.html").is_file() and (out / "viewer.html").is_file()


def test_site_command_with_no_assets_is_usage_error(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    assert main(["site", str(tmp_path / "empty"), "--out", str(tmp_path / "site")]) == 2


def test_walkthrough_traces_a_real_asset(tmp_path: Path) -> None:
    build_site([FIXTURES / "valid", FIXTURES / "invalid"], tmp_path, root=ROOT)
    data = embedded_data(tmp_path / "index.html")
    trace = data["trace"]
    assert Path(trace["path"]).name == "open_mesh.gltf"
    assert trace["loader"].startswith("glTF adapter")
    assert trace["exit"] == 1 and data["exitAll"] == 1
    checks = {c["id"]: c["status"] for c in trace["checks"]}
    assert checks["GEOM_MANIFOLD"] == "fail"
    assert checks["NODE_NAMING"] == "pass"
    assert len(checks) == 7
    assert [n["kind"] for n in trace["scene"]["nodes"]] == ["group", "mesh"]
    assert len(data["assets"]) == 7


def test_walkthrough_links_to_the_ci_run(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/asset-qc-pipeline")
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_SHA", "0123456789abcdef")
    build_site([FIXTURES / "valid"], tmp_path, root=ROOT)
    build = embedded_data(tmp_path / "index.html")["build"]
    assert build["runUrl"] == "https://github.com/someone/asset-qc-pipeline/actions/runs/42"
    assert build["commit"] == "0123456"
