"""QC review tickets: SQLite store (CRUD, history, search) and QC report sync."""

import json
from pathlib import Path

import pytest

from core.cli import main
from tracker.store import TicketError, TicketStore, fingerprint

ROOT = Path(__file__).resolve().parents[2]
INVALID = ROOT / "tests" / "fixtures" / "assets" / "invalid"


@pytest.fixture
def store(tmp_path: Path) -> TicketStore:
    return TicketStore(tmp_path / "db" / "tickets.db")


def new(store: TicketStore, **extra: object) -> dict:
    data = {"title": "Fix crate naming", "asset_path": "props/crate.gltf", "rule_id": "node_naming"}
    data.update(extra)
    return store.create(data)


def report(asset: str, *records: tuple[str, str, str | None, str]) -> dict:
    return {
        "asset_path": asset,
        "results": [
            {"asset_path": asset, "rule_id": r, "severity": s, "node": n, "message": m}
            for r, s, n, m in records
        ],
        "summary": {},
    }


# ---------------------------------------------------------------- create / read
def test_create_sets_defaults_and_history(store: TicketStore) -> None:
    ticket = new(store, node="/PRP_Crate_GRP/crate_geo")
    assert ticket["id"] == 1
    assert ticket["rule_id"] == "NODE_NAMING"  # normalized
    assert (ticket["status"], ticket["priority"], ticket["severity"]) == ("open", "medium", "ERROR")
    assert ticket["source"] == "manual" and ticket["created_at"] == ticket["updated_at"]
    assert store.get(1) == ticket
    assert [e["kind"] for e in store.events(1)] == ["created"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"asset_path": "a.gltf", "rule_id": "X"}, "title is required"),
        ({"title": "  ", "asset_path": "a.gltf", "rule_id": "X"}, "title cannot be empty"),
        (
            {"title": "t", "asset_path": "a.gltf", "rule_id": "X", "status": "done"},
            "status must be",
        ),
        ({"title": "t", "asset_path": "a.gltf", "rule_id": "X", "priority": "urgent"}, "priority"),
        ({"title": "t", "asset_path": "a.gltf", "rule_id": "X", "severity": "fatal"}, "severity"),
        ({"title": "t", "asset_path": "a.gltf", "rule_id": "X", "id": 5}, "Unknown field"),
        ({"title": "x" * 201, "asset_path": "a.gltf", "rule_id": "X"}, "Invalid ticket data"),
    ],
)
def test_create_rejects_invalid_data(store: TicketStore, data: dict, message: str) -> None:
    with pytest.raises(TicketError, match=message):
        store.create(data)
    assert store.search() == []


def test_get_missing_returns_none(store: TicketStore) -> None:
    assert store.get(99) is None


# ---------------------------------------------------------------- update
def test_update_changes_fields_and_records_history(store: TicketStore) -> None:
    ticket = new(store)
    updated = store.update(ticket["id"], {"status": "in_progress", "assignee": "Mika", "node": ""})
    assert updated is not None
    assert updated["status"] == "in_progress" and updated["assignee"] == "Mika"
    assert updated["node"] is None
    details = [e["detail"] for e in store.events(ticket["id"])]
    assert "Status: open → in_progress" in details
    assert "Assignee: nobody → Mika" in details


def test_update_without_changes_keeps_timestamp(store: TicketStore) -> None:
    ticket = new(store)
    same = store.update(ticket["id"], {"status": "open"})
    assert same is not None and same["updated_at"] == ticket["updated_at"]
    assert len(store.events(ticket["id"])) == 1


def test_update_validates_and_handles_missing(store: TicketStore) -> None:
    ticket = new(store)
    with pytest.raises(TicketError):
        store.update(ticket["id"], {"status": "closed"})
    with pytest.raises(TicketError):
        store.update(ticket["id"], {"title": ""})
    assert store.update(404, {"status": "fixed"}) is None


# ---------------------------------------------------------------- delete
def test_delete_removes_ticket_and_history(store: TicketStore) -> None:
    ticket = new(store)
    assert store.delete(ticket["id"]) is True
    assert store.get(ticket["id"]) is None
    assert store.events(ticket["id"]) == []
    assert store.delete(ticket["id"]) is False


# ---------------------------------------------------------------- search and stats
def test_search_filters_and_sorts(store: TicketStore) -> None:
    a = new(store, title="Open crate holes", rule_id="GEOM_MANIFOLD", priority="high")
    b = new(store, title="Rename rock", asset_path="env/rock.glb", priority="low", assignee="Ana")
    c = new(store, title="Freeze lamp", asset_path="props/lamp.usda", status="fixed")
    assert {t["id"] for t in store.search(status="active")} == {a["id"], b["id"]}
    assert [t["id"] for t in store.search(status="fixed")] == [c["id"]]
    assert [t["id"] for t in store.search(priority="low")] == [b["id"]]
    assert [t["id"] for t in store.search(assignee="Ana")] == [b["id"]]
    assert [t["id"] for t in store.search(q="ROCK")] == [b["id"]]
    assert [t["id"] for t in store.search(q="manifold")] == [a["id"]]
    assert [t["id"] for t in store.search(asset="props/lamp.usda")] == [c["id"]]
    assert store.search(sort="priority")[0]["id"] == a["id"]
    with pytest.raises(TicketError):
        store.search(sort="random")


def test_stats(store: TicketStore) -> None:
    new(store, priority="high", assignee="Ana")
    new(store, status="fixed", priority="high")
    new(store, status="in_progress", priority="low", assignee="Ben")
    stats = store.stats()
    assert stats["total"] == 3
    assert stats["status"] == {"open": 1, "in_progress": 1, "fixed": 1, "wont_fix": 0}
    assert stats["active_priority"] == {"low": 1, "medium": 0, "high": 1}
    assert stats["assignees"] == ["Ana", "Ben"]


def test_search_is_safe_from_sql_injection(store: TicketStore) -> None:
    new(store)
    assert store.search(q="'; DROP TABLE tickets; --") == []
    assert len(store.search()) == 1


# ---------------------------------------------------------------- QC sync
def test_sync_creates_tickets_for_errors_and_warnings_only(store: TicketStore) -> None:
    rep = report(
        "props/crate.gltf",
        ("GEOM_MANIFOLD", "ERROR", "/G/GEO", "Mesh 'GEO' has 4 boundary edge(s)"),
        ("GEOM_MANIFOLD", "WARNING", "/G/GEO", "Mesh 'GEO' has 2 edge(s) with flipped winding"),
        ("NOTE", "INFO", None, "just information"),
    )
    result = store.sync_report(rep)
    assert result.as_dict()["created"] == 2
    tickets = store.search(sort="priority")
    assert [t["priority"] for t in tickets] == ["high", "medium"]
    assert all(t["source"] == "qc" and t["status"] == "open" for t in tickets)
    assert tickets[0]["title"] == "Fix 4 boundary edge(s) on GEO"
    assert tickets[0]["title"] != tickets[1]["title"]


def test_sync_is_idempotent_and_ignores_changed_counts(store: TicketStore) -> None:
    first = report("a.gltf", ("GEOM_MANIFOLD", "ERROR", "/GEO", "has 4 boundary edge(s)"))
    second = report("a.gltf", ("GEOM_MANIFOLD", "ERROR", "/GEO", "has 2 boundary edge(s)"))
    store.sync_report(first)
    again = store.sync_report(second)
    assert again.as_dict()["created"] == 0 and again.as_dict()["unchanged"] == 1
    assert len(store.search()) == 1


def test_sync_closes_fixed_problems_and_reopens_regressions(store: TicketStore) -> None:
    broken = report("a.gltf", ("XFORM_FROZEN", "ERROR", "/GRP", "Transform is not frozen"))
    clean = report("a.gltf")
    store.sync_report(broken)
    (ticket,) = store.search()
    store.update(ticket["id"], {"status": "in_progress"})

    closed = store.sync_report(clean)
    assert closed.closed == [ticket["id"]]
    assert store.get(ticket["id"])["status"] == "fixed"  # type: ignore[index]

    reopened = store.sync_report(broken)
    assert reopened.reopened == [ticket["id"]]
    assert store.get(ticket["id"])["status"] == "open"  # type: ignore[index]
    kinds = [e["detail"] for e in store.events(ticket["id"])]
    assert "Closed: QC no longer reports it" in kinds
    assert "Reopened: QC found the problem again" in kinds


def test_sync_leaves_other_assets_and_manual_and_wont_fix_alone(store: TicketStore) -> None:
    store.sync_report(report("a.gltf", ("NODE_NAMING", "ERROR", "/x", "bad name")))
    store.sync_report(report("b.gltf", ("NODE_NAMING", "ERROR", "/y", "bad name")))
    manual = new(store, asset_path="a.gltf")
    (b_ticket,) = store.search(asset="b.gltf")
    store.update(b_ticket["id"], {"status": "wont_fix"})

    result = store.sync_report(report("a.gltf"))  # a.gltf is clean now
    assert len(result.closed) == 1
    assert store.get(manual["id"])["status"] == "open"  # type: ignore[index]
    assert store.get(b_ticket["id"])["status"] == "wont_fix"  # type: ignore[index]

    again = store.sync_report(report("b.gltf", ("NODE_NAMING", "ERROR", "/y", "bad name")))
    assert again.unchanged == [b_ticket["id"]]  # won't-fix is not reopened


def test_sync_accepts_batch_reports_from_the_cli(store: TicketStore, tmp_path: Path) -> None:
    out = tmp_path / "qc.json"
    main(["validate", str(INVALID), "-o", str(out), "--root", str(ROOT)])

    result = store.sync_report(json.loads(out.read_text(encoding="utf-8")))
    assert result.assets == 5
    assert result.as_dict()["created"] == 8  # one ticket per error record
    assets = {t["asset_path"] for t in store.search()}
    assert "tests/fixtures/assets/invalid/bad_names.gltf" in assets


def test_sync_rejects_non_reports(store: TicketStore) -> None:
    with pytest.raises(TicketError, match="Not an asset-qc report"):
        store.sync_report({"hello": "world"})


def test_fingerprint_ignores_numbers_only() -> None:
    a = fingerprint("a.gltf", "R", "/n", "has 4 edges")
    assert a == fingerprint("a.gltf", "R", "/n", "has 12 edges")
    assert a != fingerprint("a.gltf", "R", "/m", "has 4 edges")
    assert a != fingerprint("b.gltf", "R", "/n", "has 4 edges")


def test_in_memory_store_keeps_data() -> None:
    mem = TicketStore(":memory:")
    new(mem)
    assert len(mem.search()) == 1


def test_qc_title_is_short_and_specific() -> None:
    from tracker.store import qc_title

    budget = "Asset has 50,562 triangles; the budget is 50,000 per prop."
    assert (
        qc_title("TRI_BUDGET", None, "a.glb", budget)
        == "Reduce triangles: 50,562 of 50,000 allowed"
    )
    assert (
        qc_title("NODE_NAMING", "/crate_grp/PRP_Crate_geo", "a.glb", "x") == "Rename PRP_Crate_geo"
    )
    assert qc_title("XFORM_FROZEN", "/PRP_Crate_GRP", "a.glb", "x") == (
        "Freeze transforms on PRP_Crate_GRP"
    )
    nm = "Mesh 'GEO' has 1 non-manifold edge(s) shared by more than two faces."
    assert qc_title("GEOM_MANIFOLD", "/G/GEO", "a.glb", nm) == "Fix 1 non-manifold edge(s) on GEO"
    ref = "External reference 'C:/Users/artist/textures/crate_diffuse.png' is machine-specific"
    assert qc_title("PATH_PORTABILITY", None, "a.glb", ref) == (
        "Make texture path relative: crate_diffuse.png"
    )
    assert qc_title("CUSTOM", None, "a.glb", "Too shiny; lower it") == "Too shiny"
    assert qc_title("X", None, "dir/a.glb", "") == "X on a.glb"
    assert len(qc_title("X", None, "a", "w" * 300)) == 120
