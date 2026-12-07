"""SQLite storage for QC review tickets (standard library only).

A ticket is a piece of review work: one QC problem on one asset that someone has to
fix. Tickets are created by hand or synced from QC reports. Every change is recorded in
a per-ticket history.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

STATUSES = ("open", "in_progress", "fixed", "wont_fix")
PRIORITIES = ("low", "medium", "high")
SEVERITIES = ("ERROR", "WARNING", "INFO")
SOURCES = ("manual", "qc")
ACTIVE_STATUSES = ("open", "in_progress")
EDITABLE = ("title", "asset_path", "rule_id", "node", "severity", "description", "status",
            "priority", "assignee")  # fmt: skip
TRACKED = ("status", "priority", "assignee", "title")  # changes written to the history
PRIORITY_FOR_SEVERITY = {"ERROR": "high", "WARNING": "medium", "INFO": "low"}
SORTS = {
    "updated": "updated_at DESC, id DESC",
    "created": "created_at DESC, id DESC",
    "priority": "CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, updated_at DESC",
    "asset": "asset_path, rule_id, id",
}


def _q(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


SCHEMA = f"""
CREATE TABLE IF NOT EXISTS tickets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 200),
    asset_path  TEXT NOT NULL CHECK (length(trim(asset_path)) BETWEEN 1 AND 500),
    rule_id     TEXT NOT NULL CHECK (length(trim(rule_id)) BETWEEN 1 AND 64),
    node        TEXT,
    severity    TEXT NOT NULL CHECK (severity IN ({_q(SEVERITIES)})),
    description TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ({_q(STATUSES)})),
    priority    TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ({_q(PRIORITIES)})),
    assignee    TEXT NOT NULL DEFAULT '',
    source      TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ({_q(SOURCES)})),
    fingerprint TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tickets_fingerprint ON tickets (fingerprint);
CREATE INDEX IF NOT EXISTS ix_tickets_status ON tickets (status);
CREATE TABLE IF NOT EXISTS ticket_events (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets (id) ON DELETE CASCADE,
    at        TEXT NOT NULL,
    kind      TEXT NOT NULL,
    detail    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_ticket ON ticket_events (ticket_id);
"""

Ticket = dict[str, Any]


class TicketError(ValueError):
    """Invalid ticket data (maps to HTTP 422)."""


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def fingerprint(asset_path: str, rule_id: str, node: str | None, message: str) -> str:
    """Stable identity of a QC problem. Numbers are ignored, so "4 boundary edges"
    becoming "2 boundary edges" is still the same problem."""
    shape = re.sub(r"\d+(\.\d+)?", "#", message)
    raw = "\x1f".join((asset_path, rule_id, node or "", shape))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def qc_title(rule_id: str, node: str | None, asset_path: str, message: str) -> str:
    """A short, action-style title for a QC ticket ("Rename crate_grp")."""
    name = (node or "").rstrip("/").rsplit("/", 1)[-1] or Path(asset_path).name
    quoted = re.findall(r"'([^']+)'", message)
    numbers = re.findall(r"\d[\d,]*", message)
    problem = re.search(r"has (\d+ [^;.]*?\(s\))", message)
    title = {
        "NODE_NAMING": f"Rename {name}",
        "XFORM_FROZEN": f"Freeze transforms on {name}",
        "COORD_UP_AXIS": "Set the up axis to Y",
        "UNIT_SCALE": "Set units to meters (1 unit = 1 m)",
        "ASSET_LOAD": f"Fix {Path(asset_path).name} so it opens",
    }.get(rule_id)
    if title is None and rule_id == "GEOM_MANIFOLD" and problem:
        title = f"Fix {problem.group(1)} on {name}"
    if title is None and rule_id == "TRI_BUDGET" and len(numbers) >= 2:
        title = f"Reduce triangles: {numbers[0]} of {numbers[1]} allowed"
    if title is None and rule_id == "PATH_PORTABILITY" and quoted:
        title = f"Make texture path relative: {quoted[0].replace(chr(92), '/').rsplit('/', 1)[-1]}"
    if title is None:
        first = re.split(r"[;:]|\. ", message.strip(), maxsplit=1)[0].rstrip(".")
        title = first or f"{rule_id} on {name}"
    return title if len(title) <= 120 else title[:117].rstrip() + "..."


def _clean(data: dict[str, Any], *, partial: bool) -> dict[str, Any]:
    unknown = set(data) - set(EDITABLE)
    if unknown:
        raise TicketError(f"Unknown field(s): {', '.join(sorted(unknown))}")
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key == "node":
            out[key] = (str(value).strip() or None) if value is not None else None
            continue
        if value is None:
            raise TicketError(f"{key} cannot be empty")
        text = str(value).strip()
        if key in ("title", "asset_path", "rule_id") and not text:
            raise TicketError(f"{key} cannot be empty")
        out[key] = text
    checks = (("status", STATUSES), ("priority", PRIORITIES), ("severity", SEVERITIES))
    for key, allowed in checks:
        if key in out and out[key] not in allowed:
            raise TicketError(f"{key} must be one of: {', '.join(allowed)}")
    if "rule_id" in out:
        out["rule_id"] = out["rule_id"].upper()
    if not partial:
        for key in ("title", "asset_path", "rule_id"):
            if key not in out:
                raise TicketError(f"{key} is required")
        out.setdefault("severity", "ERROR")
    return out


@dataclass
class SyncResult:
    created: list[int] = field(default_factory=list)
    reopened: list[int] = field(default_factory=list)
    unchanged: list[int] = field(default_factory=list)
    closed: list[int] = field(default_factory=list)
    assets: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "assets": self.assets,
            "created": len(self.created),
            "reopened": len(self.reopened),
            "unchanged": len(self.unchanged),
            "closed": len(self.closed),
            "ticket_ids": {
                "created": self.created,
                "reopened": self.reopened,
                "closed": self.closed,
            },
        }


def asset_reports(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Accept both report shapes written by asset-qc (one asset, or ``assets: [...]``)."""
    items: list[dict[str, Any]]
    if isinstance(report.get("assets"), list):
        items = list(report["assets"])
    elif "asset_path" in report and "results" in report:
        items = [report]
    else:
        raise TicketError("Not an asset-qc report: expected 'asset_path' and 'results'")
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("results"), list):
            raise TicketError("Malformed asset-qc report entry")
    return items


class TicketStore:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._memory: sqlite3.Connection | None = None
        with self._db() as db:
            db.executescript(SCHEMA)

    # ------------------------------------------------------------------ plumbing
    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        if self.path == ":memory:":  # one shared connection, so the data survives
            if self._memory is None:
                self._memory = sqlite3.connect(":memory:", check_same_thread=False)
            conn = self._memory
        else:
            conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            raise TicketError(f"Invalid ticket data: {exc}") from exc
        except BaseException:
            conn.rollback()
            raise
        finally:
            if conn is not self._memory:
                conn.close()

    @staticmethod
    def _event(db: sqlite3.Connection, ticket_id: int, kind: str, detail: str) -> None:
        db.execute(
            "INSERT INTO ticket_events (ticket_id, at, kind, detail) VALUES (?, ?, ?, ?)",
            (ticket_id, now(), kind, detail),
        )

    @staticmethod
    def _row(row: sqlite3.Row | None) -> Ticket | None:
        return dict(row) if row is not None else None

    # ------------------------------------------------------------------ CRUD
    def create(
        self,
        data: dict[str, Any],
        *,
        source: str = "manual",
        fingerprint_value: str | None = None,
    ) -> Ticket:
        values = _clean(data, partial=False)
        stamp = now()
        values.update(source=source, fingerprint=fingerprint_value, created_at=stamp,
                      updated_at=stamp)  # fmt: skip
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        with self._db() as db:
            cur = db.execute(
                f"INSERT INTO tickets ({columns}) VALUES ({marks})", list(values.values())
            )
            ticket_id = int(cur.lastrowid or 0)
            how = "from QC" if source == "qc" else "by hand"
            self._event(db, ticket_id, "created", f"Ticket created {how}")
        created = self.get(ticket_id)
        assert created is not None
        return created

    def get(self, ticket_id: int) -> Ticket | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            return self._row(row)

    def search(
        self,
        *,
        status: str | None = None,
        priority: str | None = None,
        assignee: str | None = None,
        asset: str | None = None,
        q: str | None = None,
        sort: str = "updated",
    ) -> list[Ticket]:
        where: list[str] = []
        params: list[Any] = []
        if status == "active":
            where.append(f"status IN ({_q(ACTIVE_STATUSES)})")
        elif status:
            where.append("status = ?")
            params.append(status)
        if priority:
            where.append("priority = ?")
            params.append(priority)
        if assignee is not None:
            where.append("assignee = ?")
            params.append(assignee)
        if asset:
            where.append("asset_path = ?")
            params.append(asset)
        if q:
            like = f"%{q.strip().lower()}%"
            where.append(
                "(lower(title) LIKE ? OR lower(asset_path) LIKE ? OR lower(rule_id) LIKE ?"
                " OR lower(coalesce(node, '')) LIKE ? OR lower(description) LIKE ?"
                " OR lower(assignee) LIKE ?)"
            )
            params += [like] * 6
        order = SORTS.get(sort)
        if order is None:
            raise TicketError(f"sort must be one of: {', '.join(SORTS)}")
        sql = "SELECT * FROM tickets"
        if where:
            sql += " WHERE " + " AND ".join(where)
        with self._db() as db:
            return [dict(r) for r in db.execute(f"{sql} ORDER BY {order}", params)]

    def update(self, ticket_id: int, changes: dict[str, Any]) -> Ticket | None:
        values = _clean(changes, partial=True)
        with self._db() as db:
            row = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            if row is None:
                return None
            before = dict(row)
            changed = {k: v for k, v in values.items() if before.get(k) != v}
            if changed:
                changed["updated_at"] = now()
                assignments = ", ".join(f"{k} = ?" for k in changed)
                db.execute(
                    f"UPDATE tickets SET {assignments} WHERE id = ?",
                    [*changed.values(), ticket_id],
                )
                for key in TRACKED:
                    if key in changed:
                        old = before[key] or "nobody"
                        new = changed[key] or "nobody"
                        self._event(db, ticket_id, key, f"{key.capitalize()}: {old} → {new}")
                other = sorted(set(changed) - set(TRACKED) - {"updated_at"})
                if other:
                    self._event(db, ticket_id, "edited", "Edited " + ", ".join(other))
        return self.get(ticket_id)

    def delete(self, ticket_id: int) -> bool:
        with self._db() as db:
            return db.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,)).rowcount > 0

    def events(self, ticket_id: int) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT at, kind, detail FROM ticket_events WHERE ticket_id = ? ORDER BY id",
                (ticket_id,),
            )
            return [dict(r) for r in rows]

    def stats(self) -> dict[str, Any]:
        with self._db() as db:
            by_status = dict.fromkeys(STATUSES, 0)
            by_status.update(db.execute("SELECT status, count(*) FROM tickets GROUP BY status"))
            by_priority = dict.fromkeys(PRIORITIES, 0)
            by_priority.update(
                db.execute(
                    "SELECT priority, count(*) FROM tickets"
                    f" WHERE status IN ({_q(ACTIVE_STATUSES)}) GROUP BY priority"
                )
            )
            assignees = [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT assignee FROM tickets WHERE assignee != '' ORDER BY assignee"
                )
            ]
        return {
            "total": sum(by_status.values()),
            "status": by_status,
            "active_priority": by_priority,
            "assignees": assignees,
        }

    # ------------------------------------------------------------------ QC sync
    def sync_report(self, report: dict[str, Any], *, close_missing: bool = True) -> SyncResult:
        """Turn a QC report into tickets.

        * New ERROR/WARNING problem → new ticket (priority from severity).
        * Problem that has a *fixed* ticket → that ticket is reopened.
        * Problem that already has an active or won't-fix ticket → left alone.
        * With ``close_missing``: active QC tickets for assets in this report whose
          problem is no longer reported are marked fixed.
        """
        result = SyncResult()
        items = asset_reports(report)
        result.assets = len(items)
        seen: set[str] = set()
        scanned: set[str] = set()
        for item in items:
            asset_path = str(item["asset_path"])
            scanned.add(asset_path)
            for record in item["results"]:
                severity = str(record.get("severity", "")).upper()
                if severity not in ("ERROR", "WARNING"):
                    continue
                rule_id = str(record.get("rule_id", "UNKNOWN"))
                node = record.get("node")
                message = str(record.get("message", ""))
                fp = fingerprint(asset_path, rule_id, node, message)
                if fp in seen:
                    continue
                seen.add(fp)
                existing = self._latest_with_fingerprint(fp)
                if existing is None:
                    ticket = self.create(
                        {
                            "title": qc_title(rule_id, node, asset_path, message),
                            "asset_path": asset_path,
                            "rule_id": rule_id,
                            "node": node,
                            "severity": severity,
                            "description": message,
                            "priority": PRIORITY_FOR_SEVERITY[severity],
                        },
                        source="qc",
                        fingerprint_value=fp,
                    )
                    result.created.append(ticket["id"])
                elif existing["status"] == "fixed":
                    self._set_status(existing["id"], "open", "Reopened: QC found the problem again")
                    result.reopened.append(existing["id"])
                else:
                    result.unchanged.append(existing["id"])
        if close_missing:
            for ticket in self._active_qc_tickets(scanned):
                if ticket["fingerprint"] not in seen:
                    self._set_status(ticket["id"], "fixed", "Closed: QC no longer reports it")
                    result.closed.append(ticket["id"])
        return result

    def _latest_with_fingerprint(self, fp: str) -> Ticket | None:
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM tickets WHERE fingerprint = ? ORDER BY id DESC LIMIT 1", (fp,)
            ).fetchone()
            return self._row(row)

    def _active_qc_tickets(self, assets: Iterable[str]) -> list[Ticket]:
        wanted = list(assets)
        if not wanted:
            return []
        marks = ", ".join("?" for _ in wanted)
        with self._db() as db:
            rows = db.execute(
                f"SELECT * FROM tickets WHERE source = 'qc' AND status IN ({_q(ACTIVE_STATUSES)})"
                f" AND asset_path IN ({marks})",
                wanted,
            )
            return [dict(r) for r in rows]

    def _set_status(self, ticket_id: int, status: str, note: str) -> None:
        with self._db() as db:
            db.execute(
                "UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?",
                (status, now(), ticket_id),
            )
            self._event(db, ticket_id, "status", note)
