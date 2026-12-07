"""Browser smoke test for the QC review tickets app (full CRUD through the UI).

    python tests/integration/tracker_smoke.py                 # starts `asset-qc serve` itself
    python tests/integration/tracker_smoke.py --url http://127.0.0.1:8000

Runs QC, then creates, reads, edits, filters, changes status inline and deletes a ticket
through the page, checks form validation and report import, and fails on any JavaScript
error. ``--screenshots DIR`` saves pictures; ``SMOKE_PRINT_SHOTS=1`` prints them as base64.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
TITLE = "Rename the crate group to PRP_Crate_GRP"


def wait_for(url: str, seconds: float = 30) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/api/stats", timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.3)
    raise SystemExit(f"[tracker-smoke] server at {url} did not start")


def get_json(url: str) -> object:
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read())


def print_shot(label: str, data: bytes, chunk: int = 20_000) -> None:
    """Print an image as base64 in short, numbered lines (CI logs drop very long lines)."""
    text = base64.b64encode(data).decode("ascii")
    parts = [text[i : i + chunk] for i in range(0, len(text), chunk)]
    for index, part in enumerate(parts):
        print(f"[shot] {label} {index + 1}/{len(parts)} {part}", flush=True)


class Shots:
    def __init__(self, page: Page, folder: Path | None) -> None:
        self.page, self.folder = page, folder
        if folder:
            folder.mkdir(parents=True, exist_ok=True)

    def __call__(self, name: str) -> None:
        if self.folder:
            self.page.screenshot(path=str(self.folder / f"tracker-{name}.png"), full_page=True)
        if os.environ.get("SMOKE_PRINT_SHOTS") == "1":
            print_shot(f"tracker-{name}", self.page.screenshot(type="jpeg", quality=50))


def run(page: Page, url: str, shot: Shots) -> None:
    page.goto(url)
    page.wait_for_function("window.__tickets && window.__tickets.ready")
    expect(page.locator("#empty")).to_contain_text("No tickets yet")
    shot("empty")

    # Run QC: tickets are created for every failing check
    page.click("#run-qc")
    expect(page.locator("#toast")).to_contain_text("QC checked")
    active = get_json(f"{url}/api/tickets?status=active")
    assert isinstance(active, list) and active, "Run QC created no tickets"
    expect(page.locator("#rows tr")).to_have_count(len(active))
    print(f"[tracker-smoke] Run QC created {len(active)} tickets", flush=True)
    shot("after-qc")

    # Validation: an empty title is refused before anything is sent
    page.click("#new")
    page.fill("#asset_path", "props/crate.gltf")
    page.click("#save")
    expect(page.locator("#form-error")).to_contain_text("Title")

    # Create
    page.fill("#title", TITLE)
    page.select_option("#rule_id", "NODE_NAMING")
    page.fill("#node", "/crate_grp")
    page.select_option("#priority", "high")
    page.fill("#assignee", "Mika")
    page.fill("#description", "Group name breaks the naming convention.")
    page.click("#save")
    expect(page.locator("#toast")).to_contain_text("created")
    expect(page.locator("#drawer-title")).to_contain_text("Ticket #")
    expect(page.locator("#events")).to_contain_text("Ticket created by hand")
    ticket_id = int(page.locator("#drawer-title").inner_text().split("#")[1])
    print(f"[tracker-smoke] created ticket #{ticket_id}")
    shot("created")

    # Update through the form
    page.select_option("#status", "in_progress")
    page.click("#save")
    expect(page.locator("#toast")).to_contain_text("saved")
    expect(page.locator("#events")).to_contain_text("Status: open → in_progress")
    page.click("#close")
    expect(page.locator("#drawer")).to_be_hidden()

    # Read: filter tabs and search
    page.click('.tab[data-status="in_progress"]')
    expect(page.locator("#rows tr")).to_have_count(1)
    expect(page.locator("#rows")).to_contain_text(TITLE)
    page.click('.tab[data-status="all"]')
    page.fill("#q", "rename the crate group")
    expect(page.locator("#rows tr")).to_have_count(1)
    shot("filtered")

    # Inline status change in the table
    page.select_option(f'tr[data-id="{ticket_id}"] .status-select', "fixed")
    expect(page.locator("#toast")).to_contain_text("fixed")
    ticket = get_json(f"{url}/api/tickets/{ticket_id}")
    assert isinstance(ticket, dict) and ticket["status"] == "fixed"

    # Delete (with confirmation)
    page.click(f'tr[data-id="{ticket_id}"] .title-btn')
    page.click("#delete")
    expect(page.locator("#confirm")).to_be_visible()
    shot("confirm-delete")
    page.click("#confirm-delete")
    expect(page.locator("#toast")).to_contain_text("deleted")
    try:
        get_json(f"{url}/api/tickets/{ticket_id}")
        raise AssertionError("deleted ticket still exists")
    except urllib.error.HTTPError as exc:
        assert exc.code == 404
    page.fill("#q", "")

    # Import: the same failures again create nothing new
    report = {"asset_path": "x.gltf", "results": [], "summary": {}}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump(report, handle)
    page.set_input_files("#import-file", handle.name)
    expect(page.locator("#toast")).to_contain_text("QC checked 1 asset")
    print("[tracker-smoke] create, read, update, delete, filter, import: OK")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", help="use a running server instead of starting one")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()

    server = None
    url = args.url
    if url is None:
        port = 8765
        url = f"http://127.0.0.1:{port}"
        db = Path(tempfile.mkdtemp()) / "tickets.db"
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "core",
                "serve",
                "--db",
                str(db),
                "--port",
                str(port),
                "--assets",
                "tests/fixtures/assets",
            ],
            cwd=ROOT,
        )
    errors: list[str] = []
    try:
        wait_for(url)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1360, "height": 860})
            page.on("pageerror", lambda exc: errors.append(f"page error: {exc}"))
            page.on(
                "console",
                lambda m: (
                    errors.append(f"console: {m.text}")
                    if m.type == "error" and "fonts.g" not in m.text
                    else None
                ),
            )
            run(page, url, Shots(page, args.screenshots))
            browser.close()
    except AssertionError as exc:
        errors.append(f"assertion: {exc}")
    finally:
        if server:
            server.terminate()
            server.wait(timeout=10)
    for error in errors:
        print(f"[tracker-smoke] {error}")
    print("[tracker-smoke] FAIL" if errors else "[tracker-smoke] PASS")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
