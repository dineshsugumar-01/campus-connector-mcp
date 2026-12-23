"""Campus Connector MCP Server built with the official MCP Python SDK v2 (MCPServer)."""

import argparse
import json
import logging
from typing import Any

from mcp.server.mcpserver import MCPServer
from sqlalchemy.orm import Session, sessionmaker

from campus_connector.config import Settings, get_settings
from campus_connector.core import services
from campus_connector.core.errors import CampusError
from campus_connector.core.logging import configure_logging
from campus_connector.core.rbac import (
    Actor,
    resolve_actor_by_api_key,
    resolve_actor_by_email,
)
from campus_connector.db.base import build_session_factory, create_db_engine, init_db
from campus_connector.db.seed import seed_database

logger = logging.getLogger("campus_connector.mcp")


def _ok(data: Any) -> str:
    return json.dumps({"ok": True, "data": data}, indent=2)


def _err(exc: CampusError) -> str:
    return json.dumps(
        {"ok": False, "error_code": exc.code, "error": exc.message},
        indent=2,
    )


def _resolve_actor(session: Session, settings: Settings) -> Actor:
    """Resolve the active actor from API key (preferred) or configured email."""
    if settings.campus_api_key.strip():
        return resolve_actor_by_api_key(session, settings.campus_api_key)
    return resolve_actor_by_email(session, settings.campus_user_email)


def create_mcp_server(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    seed_on_startup: bool = True,
) -> MCPServer:
    """Construct and configure the Campus Connector MCPServer instance."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    if session_factory is None:
        engine = create_db_engine(cfg.database_url)
        init_db(engine)
        session_factory = build_session_factory(engine)
        if seed_on_startup:
            with session_factory() as session:
                seed_database(session)

    mcp = MCPServer(
        name=cfg.app_name,
        instructions=(
            "Campus Connector exposes tools to check lab schedules, inspect equipment health, "
            "search duplicate maintenance tickets, create or update tickets, and detect "
            "recurring campus issue patterns with RBAC and audit logging."
        ),
    )

    @mcp.resource("campus://labs")
    def labs_directory() -> str:
        """Read-only directory of campus laboratories, buildings, and capacities."""
        with session_factory() as session:
            labs = [lab.model_dump() for lab in services.list_labs(session)]
        return json.dumps({"labs": labs}, indent=2)

    @mcp.prompt()
    def triage_complaint(complaint: str) -> str:
        """Structured workflow prompt to investigate and triage a campus complaint."""
        return (
            "You are Campus Connector, a campus operations assistant.\n"
            f"User complaint: {complaint}\n\n"
            "Follow these steps using the available MCP tools:\n"
            "1. Check `get_lab_schedule` to see if an exam or critical class is coming up.\n"
            "2. Check `get_equipment_status` to verify reported faults.\n"
            "3. Call `search_tickets` to check for existing or duplicate open complaints.\n"
            "4. Call `get_issue_patterns` if permitted to spot recurring issues.\n"
            "5. Call `create_maintenance_ticket` with clear details and urgency.\n"
            "6. Summarize the ticket ID, priority, exam impact, and recommended next action."
        )

    @mcp.tool()
    def get_lab_schedule(lab_id: str) -> str:
        """Fetch upcoming classes and examinations for a campus lab (e.g. AI-LAB, NET-LAB)."""
        try:
            with session_factory() as session:
                actor = _resolve_actor(session, cfg)
                result = services.get_lab_schedule(session, actor, lab_id)
            return _ok(result)
        except CampusError as exc:
            return _err(exc)
        except Exception:
            logger.exception("Unexpected error in get_lab_schedule")
            return _err(CampusError("Internal error while fetching lab schedule."))

    @mcp.tool()
    def get_equipment_status(lab_id: str) -> str:
        """Check total, working, and faulty equipment counts for a campus lab."""
        try:
            with session_factory() as session:
                actor = _resolve_actor(session, cfg)
                result = services.get_equipment_status(session, actor, lab_id)
            return _ok(result)
        except CampusError as exc:
            return _err(exc)
        except Exception:
            logger.exception("Unexpected error in get_equipment_status")
            return _err(CampusError("Internal error while fetching equipment status."))

    @mcp.tool()
    def search_tickets(
        lab_id: str = "",
        status: str = "",
        keyword: str = "",
    ) -> str:
        """Search maintenance tickets by lab_id, status (open/in_progress/resolved/closed),
        or keyword to detect duplicate complaints and track progress."""
        try:
            with session_factory() as session:
                actor = _resolve_actor(session, cfg)
                tickets = services.search_tickets(
                    session,
                    actor,
                    lab_id=lab_id or None,
                    status=status or None,
                    keyword=keyword or None,
                )
            return _ok(
                {
                    "count": len(tickets),
                    "tickets": [t.model_dump() for t in tickets],
                }
            )
        except CampusError as exc:
            return _err(exc)
        except Exception:
            logger.exception("Unexpected error in search_tickets")
            return _err(CampusError("Internal error while searching tickets."))

    @mcp.tool()
    def create_maintenance_ticket(
        lab_id: str,
        description: str,
        issue_category: str = "hardware",
        priority: str = "medium",
    ) -> str:
        """Create a validated maintenance ticket. Auto-escalates priority if an exam is
        scheduled in the lab and lists any similar open complaints."""
        try:
            with session_factory() as session:
                actor = _resolve_actor(session, cfg)
                result = services.create_maintenance_ticket(
                    session,
                    actor,
                    {
                        "lab_id": lab_id,
                        "issue_category": issue_category,
                        "description": description,
                        "priority": priority,
                    },
                )
            return _ok(result)
        except CampusError as exc:
            return _err(exc)
        except Exception:
            logger.exception("Unexpected error in create_maintenance_ticket")
            return _err(CampusError("Internal error while creating maintenance ticket."))

    @mcp.tool()
    def update_ticket_status(
        ticket_id: str,
        status: str,
        assigned_to: str = "",
    ) -> str:
        """Update a ticket's status and optional assignee (requires lab_admin or admin role)."""
        try:
            with session_factory() as session:
                actor = _resolve_actor(session, cfg)
                ticket = services.update_ticket_status(
                    session,
                    actor,
                    ticket_id,
                    {"status": status, "assigned_to": assigned_to or None},
                )
            return _ok(ticket.model_dump())
        except CampusError as exc:
            return _err(exc)
        except Exception:
            logger.exception("Unexpected error in update_ticket_status")
            return _err(CampusError("Internal error while updating ticket."))

    @mcp.tool()
    def get_issue_patterns(min_count: int = 2) -> str:
        """Analyze active complaints to detect repeated lab faults and campus-wide patterns
        (requires faculty, lab_admin, or admin role)."""
        try:
            with session_factory() as session:
                actor = _resolve_actor(session, cfg)
                patterns = services.get_issue_patterns(session, actor, min_count=min_count)
            return _ok(
                {
                    "count": len(patterns),
                    "patterns": [p.model_dump() for p in patterns],
                }
            )
        except CampusError as exc:
            return _err(exc)
        except Exception:
            logger.exception("Unexpected error in get_issue_patterns")
            return _err(CampusError("Internal error while analyzing issue patterns."))

    return mcp


# Module-level instance for `mcp dev src/campus_connector/mcp_server/server.py`
mcp = create_mcp_server()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Campus Connector MCP server.")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default=None,
        help="MCP transport protocol (default: stdio or MCP_TRANSPORT env var).",
    )
    args = parser.parse_args()
    settings = get_settings()
    transport = args.transport or settings.mcp_transport
    logger.info("Starting Campus Connector MCP server with transport=%s", transport)
    if transport == "streamable-http":
        mcp.run(transport=transport, host=settings.mcp_host, port=settings.mcp_port)
    else:
        mcp.run(transport=transport)


if __name__ == "__main__":
    main()
