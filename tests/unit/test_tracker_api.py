"""REST API of the QC review tickets app (needs the ``app`` extra; skipped without it)."""

from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from tracker.api import create_app

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "tests" / "fixtures" / "assets" / "invalid"
NEW = {"title": "Fix crate naming", "asset_path": "props/crate.gltf", "rule_id": "NODE_NAMING"}


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(tmp_path / "tickets.db", assets_dir=ASSETS, root=ROOT))


def test_page_and_health(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200 and "QC review tickets" in page.text
    assert client.get("/api/health").json()["status"] == "ok"
    meta = client.get("/api/meta").json()
    assert meta["statuses"] == ["open", "in_progress", "fixed", "wont_fix"]
    assert "NODE_NAMING" in meta["rules"] and "OTHER" in meta["rules"]


def test_crud_round_trip(client: TestClient) -> None:
    created = client.post("/api/tickets", json={**NEW, "priority": "high", "assignee": "Mika"})
    assert created.status_code == 201
    ticket = created.json()
    tid = ticket["id"]
    assert ticket["status"] == "open" and ticket["source"] == "manual"

    assert client.get(f"/api/tickets/{tid}").json() == ticket
    assert [t["id"] for t in client.get("/api/tickets").json()] == [tid]

    patched = client.patch(f"/api/tickets/{tid}", json={"status": "in_progress"})
    assert patched.status_code == 200 and patched.json()["status"] == "in_progress"
    assert patched.json()["assignee"] == "Mika"  # untouched fields stay
    events = client.get(f"/api/tickets/{tid}/events").json()
    assert [e["detail"] for e in events][-1] == "Status: open → in_progress"

    assert client.delete(f"/api/tickets/{tid}").status_code == 204
    assert client.get(f"/api/tickets/{tid}").status_code == 404
    assert client.delete(f"/api/tickets/{tid}").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"asset_path": "a.gltf", "rule_id": "X"},
        {**NEW, "title": ""},
        {**NEW, "status": "done"},
        {**NEW, "priority": "urgent"},
        {**NEW, "id": 7},
    ],
)
def test_create_validation(client: TestClient, body: dict) -> None:
    assert client.post("/api/tickets", json=body).status_code == 422
    assert client.get("/api/tickets").json() == []


def test_update_validation_and_missing(client: TestClient) -> None:
    tid = client.post("/api/tickets", json=NEW).json()["id"]
    assert client.patch(f"/api/tickets/{tid}", json={"status": None}).status_code == 422
    assert client.patch(f"/api/tickets/{tid}", json={"title": "  "}).status_code == 422
    assert client.patch("/api/tickets/999", json={"status": "fixed"}).status_code == 404


def test_filters_and_stats(client: TestClient) -> None:
    client.post("/api/tickets", json={**NEW, "priority": "high"})
    client.post("/api/tickets", json={**NEW, "title": "Freeze lamp", "status": "fixed"})
    assert len(client.get("/api/tickets", params={"status": "active"}).json()) == 1
    assert len(client.get("/api/tickets", params={"q": "lamp"}).json()) == 1
    assert client.get("/api/tickets", params={"status": "nope"}).status_code == 422
    stats = client.get("/api/stats").json()
    assert stats["status"]["fixed"] == 1 and stats["total"] == 2


def test_run_qc_creates_then_is_idempotent(client: TestClient) -> None:
    first = client.post("/api/qc/run").json()
    assert first["assets"] == 5 and first["created"] == 8
    again = client.post("/api/qc/run").json()
    assert again["created"] == 0 and again["unchanged"] == 8
    tickets = client.get("/api/tickets").json()
    assert all(t["source"] == "qc" for t in tickets)


def test_run_qc_without_asset_folder_is_409(tmp_path: Path) -> None:
    bare = TestClient(create_app(tmp_path / "t.db"))
    response = bare.post("/api/qc/run")
    assert response.status_code == 409 and "--assets" in response.json()["detail"]


def test_import_report(client: TestClient) -> None:
    report = {
        "asset_path": "props/crate.gltf",
        "results": [
            {"asset_path": "props/crate.gltf", "rule_id": "TRI_BUDGET", "severity": "ERROR",
             "message": "Asset has 60,000 triangles; the budget is 50,000 per prop."}
        ],
        "summary": {},
    }  # fmt: skip
    assert client.post("/api/qc/import", json=report).json()["created"] == 1
    clean = {"asset_path": "props/crate.gltf", "results": [], "summary": {}}
    assert client.post("/api/qc/import", json=clean).json()["closed"] == 1
    assert client.post("/api/qc/import", json={"nope": 1}).status_code == 422


def test_data_persists_across_restarts(tmp_path: Path) -> None:
    db = tmp_path / "tickets.db"
    TestClient(create_app(db)).post("/api/tickets", json=NEW)
    assert len(TestClient(create_app(db)).get("/api/tickets").json()) == 1
