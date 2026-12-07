"""FastAPI web app for QC review tickets: REST API plus the management page.

Start it with ``asset-qc serve`` (needs the ``app`` extra: ``pip install -e ".[app]"``).

REST API (JSON):

    GET    /api/tickets              list, with ?status= &priority= &assignee= &asset= &q= &sort=
    POST   /api/tickets              create                         -> 201
    GET    /api/tickets/{id}         read one
    PATCH  /api/tickets/{id}         update some fields
    DELETE /api/tickets/{id}         delete                         -> 204
    GET    /api/tickets/{id}/events  change history
    GET    /api/stats                counts by status and priority
    GET    /api/meta                 allowed values and rule ids for forms
    POST   /api/qc/run               run QC on the configured asset folder and sync tickets
    POST   /api/qc/import            sync tickets from an asset-qc JSON report
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from fastapi import Body, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from core import __version__
from core.errors import UsageError
from tracker.store import TicketError, TicketStore

Status = Literal["open", "in_progress", "fixed", "wont_fix"]
Priority = Literal["low", "medium", "high"]
Severity = Literal["ERROR", "WARNING", "INFO"]
Title = Annotated[str, Field(min_length=1, max_length=200)]
AssetPath = Annotated[str, Field(min_length=1, max_length=500)]
RuleId = Annotated[str, Field(min_length=1, max_length=64)]


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title
    asset_path: AssetPath
    rule_id: RuleId
    node: str | None = None
    severity: Severity = "ERROR"
    description: str = ""
    status: Status = "open"
    priority: Priority = "medium"
    assignee: str = ""


class TicketUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title | None = None
    asset_path: AssetPath | None = None
    rule_id: RuleId | None = None
    node: str | None = None
    severity: Severity | None = None
    description: str | None = None
    status: Status | None = None
    priority: Priority | None = None
    assignee: str | None = None


class TicketOut(BaseModel):
    id: int
    title: str
    asset_path: str
    rule_id: str
    node: str | None
    severity: Severity
    description: str
    status: Status
    priority: Priority
    assignee: str
    source: Literal["manual", "qc"]
    created_at: str
    updated_at: str


class EventOut(BaseModel):
    at: str
    kind: str
    detail: str


def _run_qc(assets_dir: Path, root: Path) -> dict[str, Any]:
    from core.paths import discover_assets
    from core.pipeline import PipelineOptions, build_validators, validate_asset
    from dcc.formats import default_loader_registry
    from validators.report import reports_to_dict

    loaders = default_loader_registry()
    validators = build_validators(PipelineOptions(root=root))
    assets = discover_assets([assets_dir], loaders.extensions)
    if not assets:
        raise UsageError(f"No supported assets in {assets_dir.as_posix()}")
    reports = [validate_asset(a, loaders, validators, root) for a in assets]
    return reports_to_dict(reports)


def create_app(
    db_path: str | Path = "qc-tickets.db",
    *,
    assets_dir: Path | None = None,
    root: Path | None = None,
) -> FastAPI:
    """Build the app. ``assets_dir`` enables "Run QC"; ``root`` makes report paths relative."""
    store = TicketStore(db_path)
    base = (root or Path.cwd()).resolve()
    app = FastAPI(
        title="QC review tickets",
        version=__version__,
        description="Track the fixes for assets that fail asset-qc checks.",
    )
    app.state.store = store

    @app.exception_handler(TicketError)
    def ticket_error(_: Request, exc: TicketError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    def found(ticket: dict[str, Any] | None, ticket_id: int) -> dict[str, Any]:
        if ticket is None:
            raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} does not exist")
        return ticket

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index() -> str:
        return resources.files("tracker").joinpath("static/index.html").read_text("utf-8")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/meta")
    def meta() -> dict[str, Any]:
        from validators import default_registry

        return {
            "statuses": list(get_args(Status)),
            "priorities": list(get_args(Priority)),
            "severities": list(get_args(Severity)),
            "rules": [*default_registry.rule_ids, "ASSET_LOAD", "OTHER"],
            "assets_dir": assets_dir.as_posix() if assets_dir else None,
        }

    @app.get("/api/tickets", response_model=list[TicketOut])
    def list_tickets(
        status: Annotated[Status | Literal["active"] | None, Query()] = None,
        priority: Annotated[Priority | None, Query()] = None,
        assignee: Annotated[str | None, Query(max_length=100)] = None,
        asset: Annotated[str | None, Query(max_length=500)] = None,
        q: Annotated[str | None, Query(max_length=200)] = None,
        sort: Annotated[Literal["updated", "created", "priority", "asset"], Query()] = "updated",
    ) -> list[dict[str, Any]]:
        return store.search(
            status=status, priority=priority, assignee=assignee, asset=asset, q=q, sort=sort
        )

    @app.post("/api/tickets", response_model=TicketOut, status_code=201)
    def create_ticket(ticket: TicketCreate) -> dict[str, Any]:
        return store.create(ticket.model_dump())

    @app.get("/api/tickets/{ticket_id}", response_model=TicketOut)
    def get_ticket(ticket_id: int) -> dict[str, Any]:
        return found(store.get(ticket_id), ticket_id)

    @app.patch("/api/tickets/{ticket_id}", response_model=TicketOut)
    def update_ticket(ticket_id: int, changes: TicketUpdate) -> dict[str, Any]:
        data = changes.model_dump(exclude_unset=True)
        for key in ("title", "asset_path", "rule_id", "severity", "status", "priority"):
            if key in data and data[key] is None:
                raise TicketError(f"{key} cannot be empty")
        return found(store.update(ticket_id, data), ticket_id)

    @app.delete("/api/tickets/{ticket_id}", status_code=204)
    def delete_ticket(ticket_id: int) -> Response:
        if not store.delete(ticket_id):
            raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} does not exist")
        return Response(status_code=204)

    @app.get("/api/tickets/{ticket_id}/events", response_model=list[EventOut])
    def ticket_events(ticket_id: int) -> list[dict[str, Any]]:
        found(store.get(ticket_id), ticket_id)
        return store.events(ticket_id)

    @app.get("/api/stats")
    def stats() -> dict[str, Any]:
        return store.stats()

    @app.post("/api/qc/import")
    def import_report(
        report: Annotated[dict[str, Any], Body()],
        close_missing: bool = True,
    ) -> dict[str, Any]:
        return store.sync_report(report, close_missing=close_missing).as_dict()

    @app.post("/api/qc/run")
    def run_qc() -> dict[str, Any]:
        if assets_dir is None:
            raise HTTPException(
                status_code=409,
                detail="No asset folder configured. Start the server with --assets <folder>.",
            )
        try:
            report = _run_qc(assets_dir, base)
        except UsageError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return store.sync_report(report, close_missing=True).as_dict()

    return app
