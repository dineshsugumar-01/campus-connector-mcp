"""FastAPI application exposing Campus Connector REST endpoints and health probes."""

import logging

from fastapi import Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from campus_connector import __version__
from campus_connector.api.deps import get_current_actor, get_db
from campus_connector.config import Settings, get_settings
from campus_connector.core import services
from campus_connector.core.errors import CampusError
from campus_connector.core.logging import configure_logging
from campus_connector.core.rbac import Actor
from campus_connector.core.schemas import TicketCreateInput, TicketUpdateInput
from campus_connector.db.base import (
    build_session_factory,
    check_db_connection,
    create_db_engine,
    init_db,
)
from campus_connector.db.seed import seed_database
from campus_connector.llm.client import LLMOrchestrator

logger = logging.getLogger("campus_connector.api")


class AskRequest(BaseModel):
    prompt: str = Field(..., min_length=5, max_length=1000)


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    seed_on_startup: bool = True,
) -> FastAPI:
    """Application factory for clean production startup and isolated tests."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    if session_factory is None:
        engine = create_db_engine(cfg.database_url)
        init_db(engine)
        session_factory = build_session_factory(engine)
        if seed_on_startup:
            with session_factory() as session:
                seed_database(session)

    app = FastAPI(
        title=cfg.app_name,
        version=__version__,
        description="Production-structured REST gateway alongside the Campus Connector MCP server.",
    )
    app.state.settings = cfg
    app.state.session_factory = session_factory
    app.state.llm = LLMOrchestrator(cfg)

    @app.exception_handler(CampusError)
    async def campus_error_handler(_request: Request, exc: CampusError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content={"error_code": exc.code, "error": exc.message},
        )

    @app.get("/health", tags=["system"])
    def health(session: Session = Depends(get_db)) -> dict:
        check_db_connection(session)
        return {"status": "ok", "service": cfg.app_name, "version": __version__}

    @app.get("/api/v1/labs", tags=["labs"])
    def list_labs(session: Session = Depends(get_db)) -> dict:
        labs = [lab.model_dump() for lab in services.list_labs(session)]
        return {"labs": labs}

    @app.get("/api/v1/labs/{lab_id}/schedule", tags=["labs"])
    def lab_schedule(
        lab_id: str,
        actor: Actor = Depends(get_current_actor),
        session: Session = Depends(get_db),
    ) -> dict:
        return services.get_lab_schedule(session, actor, lab_id)

    @app.get("/api/v1/labs/{lab_id}/equipment", tags=["labs"])
    def lab_equipment(
        lab_id: str,
        actor: Actor = Depends(get_current_actor),
        session: Session = Depends(get_db),
    ) -> dict:
        return services.get_equipment_status(session, actor, lab_id)

    @app.get("/api/v1/tickets", tags=["tickets"])
    def search_tickets(
        lab_id: str | None = Query(default=None),
        status: str | None = Query(default=None),
        keyword: str | None = Query(default=None),
        actor: Actor = Depends(get_current_actor),
        session: Session = Depends(get_db),
    ) -> dict:
        tickets = services.search_tickets(
            session, actor, lab_id=lab_id, status=status, keyword=keyword
        )
        return {"count": len(tickets), "tickets": [t.model_dump() for t in tickets]}

    @app.post("/api/v1/tickets", status_code=201, tags=["tickets"])
    def create_ticket(
        payload: TicketCreateInput,
        actor: Actor = Depends(get_current_actor),
        session: Session = Depends(get_db),
    ) -> dict:
        return services.create_maintenance_ticket(session, actor, payload)

    @app.patch("/api/v1/tickets/{ticket_id}", tags=["tickets"])
    def update_ticket(
        ticket_id: str,
        payload: TicketUpdateInput,
        actor: Actor = Depends(get_current_actor),
        session: Session = Depends(get_db),
    ) -> dict:
        return services.update_ticket_status(session, actor, ticket_id, payload).model_dump()

    @app.get("/api/v1/patterns", tags=["intelligence"])
    def issue_patterns(
        min_count: int = Query(default=cfg.pattern_min_count, ge=2, le=50),
        actor: Actor = Depends(get_current_actor),
        session: Session = Depends(get_db),
    ) -> dict:
        patterns = services.get_issue_patterns(session, actor, min_count=min_count)
        return {"count": len(patterns), "patterns": [p.model_dump() for p in patterns]}

    @app.get("/api/v1/audit-logs", tags=["admin"])
    def audit_logs(
        limit: int = Query(default=50, ge=1, le=200),
        actor: Actor = Depends(get_current_actor),
        session: Session = Depends(get_db),
    ) -> dict:
        logs = services.list_audit_logs(session, actor, limit=limit)
        return {"count": len(logs), "logs": [entry.model_dump() for entry in logs]}

    @app.post("/api/v1/ask", tags=["intelligence"])
    def ask_agent(
        payload: AskRequest,
        actor: Actor = Depends(get_current_actor),
        session: Session = Depends(get_db),
    ) -> dict:
        return app.state.llm.ask(session, actor, payload.prompt)

    return app


app = create_app()
