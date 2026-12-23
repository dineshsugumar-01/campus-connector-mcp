"""Shared business logic for Campus Connector (called by both MCP and FastAPI)."""

import logging
from collections import defaultdict

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from campus_connector.core.errors import NotFoundError, ValidationError
from campus_connector.core.rbac import Actor, require_permission
from campus_connector.core.schemas import (
    AuditLogOut,
    EquipmentItemOut,
    IssuePatternOut,
    LabSummary,
    ScheduleEntryOut,
    TicketCreateInput,
    TicketOut,
    TicketUpdateInput,
)
from campus_connector.db.models import (
    AuditLog,
    EquipmentStatus,
    Lab,
    Ticket,
    TimetableEntry,
)

logger = logging.getLogger("campus_connector.services")

VALID_STATUSES = {"open", "in_progress", "resolved", "closed"}
RECOMMENDATIONS = {
    "hardware": "Inspect shared power strip, UPS health, and workstation batch before exams.",
    "network": "Audit shared switch, VLAN, or Wi-Fi controller serving affected labs.",
    "projector": "Standardize HDMI cables and schedule preventive lamp/port maintenance.",
    "software": "Verify base OS image and push a unified lab software patch.",
    "facility": "Escalate to facilities team for building-level inspection.",
    "other": "Review repeated complaints together to identify a common root cause.",
}


def _normalize_lab_id(lab_id: str) -> str:
    cleaned = lab_id.strip().upper()
    if not cleaned:
        raise ValidationError("lab_id cannot be empty.")
    return cleaned


def _get_lab_or_raise(session: Session, lab_id: str) -> Lab:
    normalized = _normalize_lab_id(lab_id)
    lab = session.scalar(select(Lab).where(Lab.lab_id == normalized))
    if not lab:
        available = session.scalars(select(Lab.lab_id).order_by(Lab.lab_id)).all()
        raise NotFoundError(
            f"Lab '{normalized}' was not found. Available labs: {', '.join(available)}."
        )
    return lab


def _record_audit(
    session: Session,
    actor: Actor,
    action: str,
    target_type: str,
    target_id: str,
    details: str = "",
) -> None:
    session.add(
        AuditLog(
            actor_email=actor.email,
            actor_role=actor.role,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
    )


def _next_ticket_id(session: Session) -> str:
    existing_ids = session.scalars(select(Ticket.ticket_id)).all()
    max_num = 0
    for tid in existing_ids:
        parts = tid.split("-")
        if len(parts) == 3 and parts[2].isdigit():
            max_num = max(max_num, int(parts[2]))
    return f"CC-2026-{max_num + 1:03d}"


def _ticket_to_out(ticket: Ticket) -> TicketOut:
    return TicketOut(
        ticket_id=ticket.ticket_id,
        lab_id=ticket.lab_id,
        issue_category=ticket.issue_category,
        description=ticket.description,
        priority=ticket.priority,
        status=ticket.status,
        reporter_email=ticket.reporter_email,
        assigned_to=ticket.assigned_to,
        created_at=ticket.created_at.isoformat(),
        updated_at=ticket.updated_at.isoformat(),
    )


def list_labs(session: Session) -> list[LabSummary]:
    """Return directory of all campus labs (read-only reference data)."""
    labs = session.scalars(select(Lab).order_by(Lab.lab_id)).all()
    return [LabSummary.model_validate(lab) for lab in labs]


def get_lab_schedule(
    session: Session,
    actor: Actor,
    lab_id: str,
) -> dict:
    """Return upcoming classes and examinations for a lab."""
    require_permission(actor, "schedule:read")
    lab = _get_lab_or_raise(session, lab_id)

    entries = session.scalars(
        select(TimetableEntry)
        .where(TimetableEntry.lab_id == lab.lab_id)
        .order_by(TimetableEntry.event_date, TimetableEntry.time_slot)
    ).all()
    has_exam = any(entry.is_exam for entry in entries)

    return {
        "lab": LabSummary.model_validate(lab).model_dump(),
        "has_upcoming_exam": has_exam,
        "schedule": [ScheduleEntryOut.model_validate(e).model_dump() for e in entries],
    }


def get_equipment_status(
    session: Session,
    actor: Actor,
    lab_id: str,
) -> dict:
    """Return working vs. faulty equipment summary for a lab."""
    require_permission(actor, "equipment:read")
    lab = _get_lab_or_raise(session, lab_id)

    items = session.scalars(
        select(EquipmentStatus)
        .where(EquipmentStatus.lab_id == lab.lab_id)
        .order_by(EquipmentStatus.item_type)
    ).all()

    total_faulty = sum(item.faulty_count for item in items)
    return {
        "lab": LabSummary.model_validate(lab).model_dump(),
        "total_faulty_items": total_faulty,
        "equipment": [EquipmentItemOut.model_validate(item).model_dump() for item in items],
    }


def search_tickets(
    session: Session,
    actor: Actor,
    lab_id: str | None = None,
    status: str | None = None,
    keyword: str | None = None,
) -> list[TicketOut]:
    """Search existing maintenance tickets to detect duplicates or check progress."""
    require_permission(actor, "ticket:read")

    query = select(Ticket).order_by(Ticket.created_at.desc())

    if lab_id and lab_id.strip():
        lab = _get_lab_or_raise(session, lab_id)
        query = query.where(Ticket.lab_id == lab.lab_id)

    if status and status.strip():
        normalized_status = status.strip().lower()
        if normalized_status not in VALID_STATUSES:
            allowed = ", ".join(sorted(VALID_STATUSES))
            raise ValidationError(f"Invalid status '{status}'. Allowed values: {allowed}.")
        query = query.where(Ticket.status == normalized_status)

    if keyword and keyword.strip():
        term = f"%{keyword.strip()}%"
        query = query.where(Ticket.description.ilike(term) | Ticket.issue_category.ilike(term))

    tickets = session.scalars(query).all()
    return [_ticket_to_out(t) for t in tickets]


def create_maintenance_ticket(
    session: Session,
    actor: Actor,
    payload: TicketCreateInput | dict,
) -> dict:
    """Validate and register a new maintenance ticket, auto-flagging similar open tickets."""
    require_permission(actor, "ticket:create")

    try:
        data = (
            payload
            if isinstance(payload, TicketCreateInput)
            else TicketCreateInput.model_validate(payload)
        )
    except PydanticValidationError as exc:
        raise ValidationError(f"Invalid ticket input: {exc.errors()[0]['msg']}") from exc

    lab = _get_lab_or_raise(session, data.lab_id)

    similar_open = session.scalars(
        select(Ticket).where(
            Ticket.lab_id == lab.lab_id,
            Ticket.issue_category == data.issue_category,
            Ticket.status.in_(["open", "in_progress"]),
        )
    ).all()

    upcoming_exam = session.scalar(
        select(TimetableEntry).where(
            TimetableEntry.lab_id == lab.lab_id,
            TimetableEntry.is_exam.is_(True),
        )
    )

    # Escalate priority automatically if an exam is scheduled and caller didn't mark critical.
    effective_priority = data.priority
    auto_escalated = False
    if upcoming_exam and data.priority in {"low", "medium"}:
        effective_priority = "high"
        auto_escalated = True

    ticket = Ticket(
        ticket_id=_next_ticket_id(session),
        lab_id=lab.lab_id,
        issue_category=data.issue_category,
        description=data.description.strip(),
        priority=effective_priority,
        status="open",
        reporter_email=actor.email,
        assigned_to=(
            "labadmin@campus.edu" if effective_priority in {"high", "critical"} else "unassigned"
        ),
    )
    session.add(ticket)
    _record_audit(
        session=session,
        actor=actor,
        action="ticket.create",
        target_type="ticket",
        target_id=ticket.ticket_id,
        details=f"lab={lab.lab_id} category={data.issue_category} priority={effective_priority}",
    )
    session.commit()
    session.refresh(ticket)
    logger.info("Created ticket %s for %s by %s", ticket.ticket_id, lab.lab_id, actor.email)

    return {
        "ticket": _ticket_to_out(ticket).model_dump(),
        "auto_escalated_for_exam": auto_escalated,
        "upcoming_exam": upcoming_exam.course_or_event if upcoming_exam else None,
        "similar_open_tickets": [t.ticket_id for t in similar_open],
    }


def update_ticket_status(
    session: Session,
    actor: Actor,
    ticket_id: str,
    payload: TicketUpdateInput | dict,
) -> TicketOut:
    """Update ticket status/assignee (restricted to lab_admin and admin roles)."""
    require_permission(actor, "ticket:update")

    try:
        data = (
            payload
            if isinstance(payload, TicketUpdateInput)
            else TicketUpdateInput.model_validate(payload)
        )
    except PydanticValidationError as exc:
        raise ValidationError(f"Invalid update input: {exc.errors()[0]['msg']}") from exc

    normalized_id = ticket_id.strip().upper()
    ticket = session.scalar(select(Ticket).where(Ticket.ticket_id == normalized_id))
    if not ticket:
        raise NotFoundError(f"Ticket '{normalized_id}' was not found.")

    old_status = ticket.status
    ticket.status = data.status
    if data.assigned_to is not None and data.assigned_to.strip():
        ticket.assigned_to = data.assigned_to.strip().lower()

    _record_audit(
        session=session,
        actor=actor,
        action="ticket.update",
        target_type="ticket",
        target_id=ticket.ticket_id,
        details=f"status:{old_status}->{ticket.status} assigned_to={ticket.assigned_to}",
    )
    session.commit()
    session.refresh(ticket)
    logger.info(
        "Updated ticket %s (%s -> %s) by %s",
        ticket.ticket_id,
        old_status,
        ticket.status,
        actor.email,
    )
    return _ticket_to_out(ticket)


def get_issue_patterns(
    session: Session,
    actor: Actor,
    min_count: int = 2,
) -> list[IssuePatternOut]:
    """Detect repeated unresolved issues within one lab or across multiple labs."""
    require_permission(actor, "pattern:read")
    if min_count < 2:
        raise ValidationError("min_count must be at least 2.")

    active_tickets = session.scalars(
        select(Ticket).where(Ticket.status.in_(["open", "in_progress"]))
    ).all()

    by_lab_cat: dict[tuple[str, str], list[Ticket]] = defaultdict(list)
    by_cat: dict[str, list[Ticket]] = defaultdict(list)

    for ticket in active_tickets:
        by_lab_cat[(ticket.lab_id, ticket.issue_category)].append(ticket)
        by_cat[ticket.issue_category].append(ticket)

    patterns: list[IssuePatternOut] = []

    for (lab_id, category), tickets in sorted(by_lab_cat.items()):
        if len(tickets) >= min_count:
            patterns.append(
                IssuePatternOut(
                    scope="lab_and_category",
                    category=category,
                    lab_id=lab_id,
                    affected_labs=[lab_id],
                    ticket_count=len(tickets),
                    ticket_ids=[t.ticket_id for t in tickets],
                    recommendation=RECOMMENDATIONS.get(category, RECOMMENDATIONS["other"]),
                )
            )

    for category, tickets in sorted(by_cat.items()):
        labs = sorted({t.lab_id for t in tickets})
        if len(labs) >= 2 and len(tickets) >= min_count:
            patterns.append(
                IssuePatternOut(
                    scope="campus_wide_category",
                    category=category,
                    lab_id=None,
                    affected_labs=labs,
                    ticket_count=len(tickets),
                    ticket_ids=[t.ticket_id for t in tickets],
                    recommendation=RECOMMENDATIONS.get(category, RECOMMENDATIONS["other"]),
                )
            )

    return patterns


def list_audit_logs(session: Session, actor: Actor, limit: int = 50) -> list[AuditLogOut]:
    """Return recent audit logs (admin only)."""
    require_permission(actor, "audit:read")
    safe_limit = max(1, min(limit, 200))
    logs = session.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(safe_limit)
    ).all()
    return [
        AuditLogOut(
            id=log.id,
            actor_email=log.actor_email,
            actor_role=log.actor_role,
            action=log.action,
            target_type=log.target_type,
            target_id=log.target_id,
            details=log.details,
            created_at=log.created_at.isoformat(),
        )
        for log in logs
    ]
