"""Headless-browser smoke test for the 3D QC viewer.

    python tests/integration/site_smoke.py site/index.html --screenshots site-smoke

Opens the page in headless Chromium (Playwright), clicks every asset, and fails on any
JavaScript error, an asset list that doesn't match the data, or an asset with geometry
that draws zero triangles. Saves a screenshot per asset.

``--stub-three`` replaces three.js with a do-nothing stand-in so the page's interface
can be tested on a machine without internet access (no triangle checks then).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import Route, sync_playwright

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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("page", type=Path)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--stub-three", action="store_true")
    args = parser.parse_args()

    html = args.page.read_text(encoding="utf-8")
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
        page.goto(args.page.resolve().as_uri())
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
                page.screenshot(path=str(args.screenshots / f"{name}.png"))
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
