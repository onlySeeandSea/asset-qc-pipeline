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
import base64
import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import Page, Route, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

STUB_CORE = """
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
"""


def three_stub(*pages: str) -> str:
    """A do-nothing three.js stand-in exporting every name the pages use."""
    names: set[str] = set()
    for html in pages:
        names.update(re.findall(r"THREE\.([A-Za-z_][A-Za-z0-9_]*)", html))
        for group in re.findall(r"import \{([^}]*)\} from \"three/addons/", html):
            names.update(n.strip() for n in group.split(",") if n.strip())
    exports = "\n".join(f"export const {n} = make();" for n in sorted(names))
    return STUB_CORE + exports


def check_3d(page: Page, module: str, step: int, errors: list[str]) -> None:
    """The 3D scene must be loaded, painted, and lit on the same stage as the 2D flow."""
    try:
        page.wait_for_function(
            f"window.__qc3d && window.__qc3d.ready && window.__qc3d.module === '{module}'",
            timeout=15_000,
        )
    except PlaywrightTimeout:
        errors.append(f"{module} step {step}: 3D scene did not load")
        return
    page.wait_for_timeout(1100)  # let the camera finish gliding
    lit_2d = page.evaluate(
        "[...document.querySelectorAll('.flow .stage')]"
        ".findIndex(s => s.classList.contains('active'))"
    )
    state = page.evaluate("({...window.__qc3d})")
    if state["active"] != lit_2d:
        errors.append(f"{module} step {step}: 3D lights stage {state['active']}, flow {lit_2d}")
    if not state["painted"]:
        errors.append(f"{module} step {step}: 3D scene drew nothing")
    if step in (1, 4) or (module == "automation" and step == 7):
        print_shot(page, f"{module}-{step}")


def print_shot(page: Page, label: str) -> None:
    """Print a small JPEG of the 3D scene as base64 (SMOKE_PRINT_SHOTS=1), for remote review."""
    if os.environ.get("SMOKE_PRINT_SHOTS") != "1":
        return
    data = page.locator(".scene3d").screenshot(type="jpeg", quality=55)
    print(f"[shot] {label} {base64.b64encode(data).decode('ascii')}")


def walk_lesson(page: Page, index: Path, shots: Path | None, errors: list[str]) -> None:
    """The lightboard lesson: every chapter and step draws and captions; playback runs."""
    page.goto(index.resolve().as_uri())
    page.locator("button.lesson-card").click()
    page.wait_for_function("window.__qcExplainer.module === 'lesson'")
    beats = page.evaluate("window.__qcLesson.beats")
    if page.locator(".chapters button").count() != len(beats):
        errors.append("lesson chapter list does not match the chapters")
    captions = set()
    for chapter, count in enumerate(beats, start=1):
        for beat in range(count):
            state = page.evaluate("window.__qcLesson.state()")
            if (state["ch"], state["beat"]) != (chapter - 1, beat):
                errors.append(f"lesson: expected chapter {chapter} step {beat + 1}, got {state}")
            if page.locator(".board-svg g.beat").count() != beat + 1:
                errors.append(f"lesson chapter {chapter} step {beat + 1}: board not drawn")
            captions.add(page.locator(".caption").inner_text())
            if beat == count - 1 and shots:
                page.wait_for_timeout(3000)
                page.locator(".board").screenshot(path=str(shots / f"lesson-{chapter}.png"))
            page.click("button[aria-label='Next step']")
        print(f"[site-smoke] lesson chapter {chapter}/{len(beats)}: {count} steps")
    if len(captions) != sum(beats):
        errors.append("lesson: some steps share a caption or have none")
    page.locator(".chapters button").first.click()
    page.click(".play")
    page.wait_for_timeout(2500)
    if not page.evaluate("window.__qcLesson.state().playing"):
        errors.append("lesson: Play did not start playback")
    if page.locator(".time").inner_text().startswith("00:00 "):
        errors.append("lesson: the clock did not move while playing")
    page.locator(".board").press(" ")
    if page.evaluate("window.__qcLesson.state().playing"):
        errors.append("lesson: Space did not pause")


def walk_explainer(
    page: Page, index: Path, shots: Path | None, errors: list[str], stubbed: bool
) -> None:
    page.goto(index.resolve().as_uri())
    page.wait_for_function("window.__qcExplainer && window.__qcExplainer.ready", timeout=30_000)
    if page.locator("button.module").count() != 3:
        errors.append("landing page should offer the lesson and 2 modules")
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shots / "explainer-landing.png"), full_page=True)
    walk_lesson(page, index, shots, errors)
    for module_index, module in enumerate(("pipeline", "automation")):
        page.goto(index.resolve().as_uri())
        page.locator(".modules button.module").nth(module_index).click()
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
            if not stubbed:
                check_3d(page, module, step, errors)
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
    stub_js = three_stub(html, (args.site / "index.html").read_text(encoding="utf-8"))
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
                    route.fulfill(status=200, content_type="text/javascript", body=stub_js)
                elif url.startswith("http"):
                    route.fulfill(status=200, body="")  # fonts
                else:
                    route.continue_()

            page.route("**/*", offline)
        walk_explainer(page, args.site / "index.html", args.screenshots, errors, args.stub_three)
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
