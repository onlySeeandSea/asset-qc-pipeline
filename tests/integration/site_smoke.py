"""Headless-browser smoke test for the generated site.

    python tests/integration/site_smoke.py site --screenshots site-smoke

Walkthrough (index.html): opens both modules, steps through every step with the Next
button and the arrow keys, and checks the step count and the lit flow stage.
3D viewer (viewer.html): clicks every asset and fails on an asset list that doesn't
match the data or an asset with geometry that draws zero triangles.
Any JavaScript error anywhere fails the run. Saves a screenshot of every step and asset.

``--stub-three`` replaces three.js with a do-nothing stand-in so the page's interface
can be tested on a machine without internet access (no triangle checks then).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import Page, Route, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

THREE_STUB = """
const handler = {
  get(target, prop) {
    if (prop === Symbol.toPrimitive) return () => 0;
    if (prop === "then") return undefined;
    if (!(prop in target)) target[prop] = make();
    return target[prop];
  },
  set(target, prop, value) {
    Object.defineProperty(target, prop, { value, writable: true, configurable: true });
    return true;
  },
  apply() { return make(); },
  construct() { return make(); },
};
function make() { return new Proxy(function () {}, handler); }
export const WebGLRenderer = make(), Scene = make(), PerspectiveCamera = make(),
  HemisphereLight = make(), DirectionalLight = make(), GridHelper = make(), AxesHelper = make(),
  Group = make(), Box3 = make(), Vector3 = make(), BufferGeometry = make(),
  BufferAttribute = make(), Float32BufferAttribute = make(), LineBasicMaterial = make(),
  LineSegments = make(), MeshStandardMaterial = make(), Mesh = make(), BoxHelper = make(),
  DoubleSide = 2;
export const OrbitControls = make();
"""


def walk_explainer(page: Page, index: Path, shots: Path | None, errors: list[str]) -> None:
    page.goto(index.resolve().as_uri())
    page.wait_for_function("window.__qcExplainer && window.__qcExplainer.ready", timeout=30_000)
    if page.locator("button.module").count() != 2:
        errors.append("landing page should offer 2 modules")
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shots / "explainer-landing.png"), full_page=True)
    for module_index, module in enumerate(("pipeline", "automation")):
        page.goto(index.resolve().as_uri())
        page.locator("button.module").nth(module_index).click()
        page.wait_for_function(f"window.__qcExplainer.module === '{module}'")
        total = page.evaluate(f"window.__qcExplainer.steps.{module}")
        for step in range(1, total + 1):
            state = page.evaluate("({...window.__qcExplainer})")
            if state["module"] != module or state["step"] != step:
                errors.append(
                    f"{module}: expected step {step}, got {state['module']} {state['step']}"
                )
            if page.locator(".stage.active").count() != 1:
                errors.append(f"{module} step {step}: no single lit stage in the flow")
            if not page.locator(".detail .body").inner_text().strip():
                errors.append(f"{module} step {step}: empty step")
            if shots:
                page.screenshot(path=str(shots / f"explainer-{module}-{step}.png"), full_page=True)
            title = page.locator("#step-title").inner_text()
            print(f"[site-smoke] {module} step {step}/{total}: {title}")
            if step < total:
                page.locator(".nav .next").click()
                page.wait_for_function(f"window.__qcExplainer.step === {step + 1}")
        page.keyboard.press("ArrowLeft")  # keyboard navigation goes back one step
        try:
            page.wait_for_function(
                f"window.__qcExplainer.step === {max(total - 1, 1)}", timeout=5000
            )
        except PlaywrightTimeout:
            errors.append(f"{module}: ArrowLeft did not go back a step")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("site", type=Path, help="folder with index.html and viewer.html")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--stub-three", action="store_true")
    args = parser.parse_args()

    viewer_page = args.site / "viewer.html"
    html = viewer_page.read_text(encoding="utf-8")
    match = re.search(r'<script id="qc-data" type="application/json">(.*?)</script>', html, re.S)
    if not match:
        print("[site-smoke] FAIL: no embedded QC data")
        return 1
    data = json.loads(match.group(1))
    errors: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.on("pageerror", lambda exc: errors.append(f"page error: {exc}"))
        page.on(
            "console",
            lambda msg: errors.append(f"console: {msg.text}") if msg.type == "error" else None,
        )
        if args.stub_three:

            def offline(route: Route) -> None:
                url = route.request.url
                if "/three@" in url:
                    route.fulfill(status=200, content_type="text/javascript", body=THREE_STUB)
                elif url.startswith("http"):
                    route.fulfill(status=200, body="")  # fonts
                else:
                    route.continue_()

            page.route("**/*", offline)
        walk_explainer(page, args.site / "index.html", args.screenshots, errors)
        page.goto(viewer_page.resolve().as_uri())
        page.wait_for_function("window.__qcViewer && window.__qcViewer.ready", timeout=30_000)

        buttons = page.locator("button.asset")
        if buttons.count() != len(data["assets"]):
            errors.append(f"asset list shows {buttons.count()}, data has {len(data['assets'])}")

        for index in range(buttons.count()):
            buttons.nth(index).click()
            page.wait_for_timeout(250)
            state = page.evaluate("({...window.__qcViewer})")
            asset = next(a for a in data["assets"] if a["path"] == state["selected"])
            rows = page.locator(".results tbody tr").count()
            if rows != len(asset["report"]["results"]):
                errors.append(f"{asset['path']}: table has {rows} rows")
            drawable = asset["scene"] and any("indices" in n for n in asset["scene"]["nodes"])
            if drawable and not args.stub_three and not state["triangles"]:
                errors.append(f"{asset['path']}: drew no triangles")
            if args.screenshots:
                args.screenshots.mkdir(parents=True, exist_ok=True)
                name = re.sub(r"[^A-Za-z0-9._-]+", "_", asset["path"])
                page.screenshot(path=str(args.screenshots / f"viewer-{name}.png"))
            print(f"[site-smoke] {asset['status']:<4} {asset['path']} ({state['triangles']} tris)")

        node_rows = page.locator(".results tr[data-node]")
        if node_rows.count():
            node_rows.first.click()  # exercise "frame this node"
        browser.close()

    for error in errors:
        print(f"[site-smoke] {error}")
    print("[site-smoke] FAIL" if errors else "[site-smoke] PASS")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
