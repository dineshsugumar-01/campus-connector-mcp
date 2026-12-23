"""Tests for Campus Connector core services, RBAC, MCP tools, and FastAPI endpoints."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from campus_connector.api.main import create_app
from campus_connector.config import Settings
from campus_connector.core import services
from campus_connector.core.errors import AuthorizationError, NotFoundError, ValidationError
from campus_connector.core.rbac import resolve_actor_by_email
from campus_connector.db.base import build_session_factory, create_db_engine, init_db
from campus_connector.db.seed import seed_database
from campus_connector.mcp_server.server import create_mcp_server


@pytest.fixture()
def db_factory() -> sessionmaker[Session]:
    """Fresh isolated in-memory database seeded for each test."""
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    factory = build_session_factory(engine)
    with factory() as session:
        seed_database(session)
    return factory


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        database_url="sqlite:///:memory:",
        campus_user_email="labadmin@campus.edu",
        campus_api_key="",
        llm_enabled=False,
    )


def test_seed_is_idempotent(db_factory: sessionmaker[Session]) -> None:
    with db_factory() as session:
        counts = seed_database(session)
    assert counts == {"users": 0, "labs": 0, "timetable": 0, "equipment": 0, "tickets": 0}


def test_get_lab_schedule_and_unknown_lab(db_factory: sessionmaker[Session]) -> None:
    with db_factory() as session:
        student = resolve_actor_by_email(session, "student@campus.edu")
        result = services.get_lab_schedule(session, student, "ai-lab")
        assert result["lab"]["lab_id"] == "AI-LAB"
        assert result["has_upcoming_exam"] is True

        with pytest.raises(NotFoundError):
            services.get_lab_schedule(session, student, "MISSING-LAB")


def test_get_equipment_status_and_empty_input(db_factory: sessionmaker[Session]) -> None:
    with db_factory() as session:
        student = resolve_actor_by_email(session, "student@campus.edu")
        status = services.get_equipment_status(session, student, "AI-LAB")
        assert status["total_faulty_items"] == 10

        with pytest.raises(ValidationError):
            services.get_equipment_status(session, student, "   ")


def test_search_tickets_filters_and_validation(db_factory: sessionmaker[Session]) -> None:
    with db_factory() as session:
        student = resolve_actor_by_email(session, "student@campus.edu")
        open_ai = services.search_tickets(session, student, lab_id="AI-LAB", status="open")
        assert len(open_ai) == 1
        assert open_ai[0].ticket_id == "CC-2026-001"

        wifi_matches = services.search_tickets(session, student, keyword="wi-fi")
        assert len(wifi_matches) == 2

        with pytest.raises(ValidationError):
            services.search_tickets(session, student, status="unknown_status")


def test_create_ticket_escalates_for_exam_and_flags_duplicates(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        student = resolve_actor_by_email(session, "student@campus.edu")
        created = services.create_maintenance_ticket(
            session,
            student,
            {
                "lab_id": "AI-LAB",
                "issue_category": "hardware",
                "description": "10 AI lab computers are not booting before exam",
                "priority": "medium",
            },
        )
        assert created["ticket"]["ticket_id"] == "CC-2026-006"
        assert created["ticket"]["priority"] == "high"
        assert created["auto_escalated_for_exam"] is True
        assert "CC-2026-001" in created["similar_open_tickets"]

        with pytest.raises(ValidationError):
            services.create_maintenance_ticket(
                session,
                student,
                {"lab_id": "AI-LAB", "description": "bad", "priority": "urgent"},
            )


def test_rbac_ticket_update_and_audit_logs(db_factory: sessionmaker[Session]) -> None:
    with db_factory() as session:
        student = resolve_actor_by_email(session, "student@campus.edu")
        lab_admin = resolve_actor_by_email(session, "labadmin@campus.edu")
        admin = resolve_actor_by_email(session, "admin@campus.edu")

        with pytest.raises(AuthorizationError):
            services.update_ticket_status(session, student, "CC-2026-001", {"status": "resolved"})

        updated = services.update_ticket_status(
            session,
            lab_admin,
            "CC-2026-001",
            {"status": "in_progress", "assigned_to": "labadmin@campus.edu"},
        )
        assert updated.status == "in_progress"

        with pytest.raises(AuthorizationError):
            services.list_audit_logs(session, lab_admin)

        logs = services.list_audit_logs(session, admin)
        assert any(entry.action == "ticket.update" for entry in logs)


def test_issue_patterns_and_rbac(db_factory: sessionmaker[Session]) -> None:
    with db_factory() as session:
        student = resolve_actor_by_email(session, "student@campus.edu")
        faculty = resolve_actor_by_email(session, "faculty@campus.edu")

        with pytest.raises(AuthorizationError):
            services.get_issue_patterns(session, student)

        patterns = services.get_issue_patterns(session, faculty, min_count=2)
        scopes = {(p.scope, p.category, p.lab_id) for p in patterns}
        assert ("lab_and_category", "hardware", "AI-LAB") in scopes
        assert ("campus_wide_category", "network", None) in scopes

        with pytest.raises(ValidationError):
            services.get_issue_patterns(session, faculty, min_count=1)


def test_mcp_server_discovery_and_tool_execution(
    db_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    server = create_mcp_server(
        settings=test_settings,
        session_factory=db_factory,
        seed_on_startup=False,
    )

    tools = asyncio.run(server.list_tools())
    tool_names = {tool.name for tool in tools}
    assert tool_names == {
        "get_lab_schedule",
        "get_equipment_status",
        "search_tickets",
        "create_maintenance_ticket",
        "update_ticket_status",
        "get_issue_patterns",
    }

    resources = asyncio.run(server.list_resources())
    assert any(str(r.uri) == "campus://labs" for r in resources)

    prompts = asyncio.run(server.list_prompts())
    assert any(p.name == "triage_complaint" for p in prompts)

    equip_result = asyncio.run(server.call_tool("get_equipment_status", {"lab_id": "AI-LAB"}))
    equip_data = json.loads(equip_result.content[0].text)
    assert equip_data["ok"] is True
    assert equip_data["data"]["total_faulty_items"] == 10

    bad_result = asyncio.run(server.call_tool("get_lab_schedule", {"lab_id": "NOPE"}))
    bad_data = json.loads(bad_result.content[0].text)
    assert bad_data["ok"] is False
    assert bad_data["error_code"] == "NOT_FOUND"


def test_fastapi_endpoints_auth_and_lifecycle(
    db_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(settings=test_settings, session_factory=db_factory, seed_on_startup=False)
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    assert len(client.get("/api/v1/labs").json()["labs"]) == 4

    # Missing/invalid API key -> 401
    assert client.get("/api/v1/tickets").status_code == 401
    assert (
        client.get("/api/v1/tickets", headers={"X-API-Key": "wrong-key"}).status_code == 401
    )

    student_headers = {"X-API-Key": "cc-student-demo-key"}
    admin_headers = {"X-API-Key": "cc-admin-demo-key"}

    create_resp = client.post(
        "/api/v1/tickets",
        headers=student_headers,
        json={
            "lab_id": "AI-LAB",
            "issue_category": "hardware",
            "description": "Row 2 machines lose power intermittently",
            "priority": "low",
        },
    )
    assert create_resp.status_code == 201
    ticket_id = create_resp.json()["ticket"]["ticket_id"]
    assert create_resp.json()["auto_escalated_for_exam"] is True

    # Student cannot update status or read patterns/audit logs
    assert (
        client.patch(
            f"/api/v1/tickets/{ticket_id}",
            headers=student_headers,
            json={"status": "resolved"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/patterns", headers=student_headers).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=student_headers).status_code == 403

    # Admin can update, view patterns, and view audit logs
    assert (
        client.patch(
            f"/api/v1/tickets/{ticket_id}",
            headers=admin_headers,
            json={"status": "resolved"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/patterns", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/audit-logs", headers=admin_headers).status_code == 200

    # LLM disabled returns clean 502 error
    llm_resp = client.post(
        "/api/v1/ask",
        headers=student_headers,
        json={"prompt": "Check AI-LAB issues for tomorrow exam"},
    )
    assert llm_resp.status_code == 502
