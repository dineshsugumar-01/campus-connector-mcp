"""Idempotent sample data seeder for Campus Connector."""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from campus_connector.config import get_settings
from campus_connector.core.rbac import hash_api_key
from campus_connector.db.base import build_session_factory, create_db_engine, init_db
from campus_connector.db.models import EquipmentStatus, Lab, Ticket, TimetableEntry, User

# Demo API keys exist strictly for local development and assignment testing.
# Override or rotate keys via environment/database management in real deployments.
DEMO_USERS = [
    {
        "email": "student@campus.edu",
        "name": "Aarav Student",
        "role": "student",
        "department": "AI & Data Science",
        "api_key": "cc-student-demo-key",
    },
    {
        "email": "faculty@campus.edu",
        "name": "Dr. Meera Faculty",
        "role": "faculty",
        "department": "Computer Science",
        "api_key": "cc-faculty-demo-key",
    },
    {
        "email": "labadmin@campus.edu",
        "name": "Karthik Lab Admin",
        "role": "lab_admin",
        "department": "IT Infrastructure",
        "api_key": "cc-labadmin-demo-key",
    },
    {
        "email": "admin@campus.edu",
        "name": "Campus Operations Admin",
        "role": "admin",
        "department": "Administration",
        "api_key": "cc-admin-demo-key",
    },
]

DEMO_LABS = [
    {
        "lab_id": "AI-LAB",
        "name": "Artificial Intelligence Laboratory",
        "building": "Tech Block A",
        "department": "AI & Data Science",
        "capacity": 60,
    },
    {
        "lab_id": "NET-LAB",
        "name": "Computer Networks Laboratory",
        "building": "Tech Block A",
        "department": "Computer Science",
        "capacity": 50,
    },
    {
        "lab_id": "IOT-LAB",
        "name": "Internet of Things Laboratory",
        "building": "Innovation Center",
        "department": "Electronics",
        "capacity": 40,
    },
    {
        "lab_id": "SEM-HALL-1",
        "name": "Seminar Hall 1",
        "building": "Main Block",
        "department": "Shared",
        "capacity": 120,
    },
]


def seed_database(session: Session) -> dict[str, int]:
    """Insert demo campus records if they do not already exist."""
    counts = {"users": 0, "labs": 0, "timetable": 0, "equipment": 0, "tickets": 0}

    for user_data in DEMO_USERS:
        exists = session.scalar(select(User).where(User.email == user_data["email"]))
        if not exists:
            session.add(
                User(
                    email=user_data["email"],
                    name=user_data["name"],
                    role=user_data["role"],
                    department=user_data["department"],
                    api_key_hash=hash_api_key(user_data["api_key"]),
                    is_active=True,
                )
            )
            counts["users"] += 1

    for lab_data in DEMO_LABS:
        exists = session.scalar(select(Lab).where(Lab.lab_id == lab_data["lab_id"]))
        if not exists:
            session.add(Lab(**lab_data))
            counts["labs"] += 1

    session.flush()

    today = date.today()
    tomorrow = today + timedelta(days=1)

    if session.scalar(select(TimetableEntry.id).limit(1)) is None:
        entries = [
            TimetableEntry(
                lab_id="AI-LAB",
                event_date=today.isoformat(),
                time_slot="09:00-11:00",
                course_or_event="Machine Learning Lab Session",
                is_exam=False,
            ),
            TimetableEntry(
                lab_id="AI-LAB",
                event_date=tomorrow.isoformat(),
                time_slot="10:00-13:00",
                course_or_event="AI Practical Examination",
                is_exam=True,
            ),
            TimetableEntry(
                lab_id="NET-LAB",
                event_date=tomorrow.isoformat(),
                time_slot="14:00-16:00",
                course_or_event="Computer Networks Practical",
                is_exam=False,
            ),
            TimetableEntry(
                lab_id="IOT-LAB",
                event_date=tomorrow.isoformat(),
                time_slot="09:30-12:00",
                course_or_event="Embedded Systems Workshop",
                is_exam=False,
            ),
            TimetableEntry(
                lab_id="SEM-HALL-1",
                event_date=tomorrow.isoformat(),
                time_slot="11:00-12:30",
                course_or_event="Department Guest Lecture",
                is_exam=False,
            ),
        ]
        session.add_all(entries)
        counts["timetable"] = len(entries)

    if session.scalar(select(EquipmentStatus.id).limit(1)) is None:
        items = [
            EquipmentStatus(
                lab_id="AI-LAB",
                item_type="desktop_pc",
                total_count=60,
                working_count=50,
                faulty_count=10,
                notes="Workstations AI-21 to AI-30 fail to boot after power surge",
            ),
            EquipmentStatus(
                lab_id="AI-LAB",
                item_type="projector",
                total_count=1,
                working_count=1,
                faulty_count=0,
                notes="Operational",
            ),
            EquipmentStatus(
                lab_id="NET-LAB",
                item_type="desktop_pc",
                total_count=50,
                working_count=48,
                faulty_count=2,
                notes="Two NIC cards awaiting replacement",
            ),
            EquipmentStatus(
                lab_id="NET-LAB",
                item_type="wifi_ap",
                total_count=2,
                working_count=1,
                faulty_count=1,
                notes="AP-BlockA-2 drops packets intermittently",
            ),
            EquipmentStatus(
                lab_id="IOT-LAB",
                item_type="wifi_ap",
                total_count=1,
                working_count=0,
                faulty_count=1,
                notes="Frequent disconnections reported during labs",
            ),
            EquipmentStatus(
                lab_id="SEM-HALL-1",
                item_type="projector",
                total_count=2,
                working_count=1,
                faulty_count=1,
                notes="HDMI input on ceiling projector flickers",
            ),
        ]
        session.add_all(items)
        counts["equipment"] = len(items)

    seed_tickets = [
        {
            "ticket_id": "CC-2026-001",
            "lab_id": "AI-LAB",
            "issue_category": "hardware",
            "description": "4 computers near row 3 fail to boot to OS",
            "priority": "high",
            "status": "open",
            "reporter_email": "student@campus.edu",
            "assigned_to": "labadmin@campus.edu",
        },
        {
            "ticket_id": "CC-2026-002",
            "lab_id": "AI-LAB",
            "issue_category": "hardware",
            "description": "Multiple AI lab workstations show no display output",
            "priority": "high",
            "status": "in_progress",
            "reporter_email": "faculty@campus.edu",
            "assigned_to": "labadmin@campus.edu",
        },
        {
            "ticket_id": "CC-2026-003",
            "lab_id": "NET-LAB",
            "issue_category": "network",
            "description": "Wi-Fi disconnects every 10 minutes during practicals",
            "priority": "medium",
            "status": "open",
            "reporter_email": "student@campus.edu",
            "assigned_to": "unassigned",
        },
        {
            "ticket_id": "CC-2026-004",
            "lab_id": "IOT-LAB",
            "issue_category": "network",
            "description": "Wi-Fi access point drops connections for all ESP32 boards",
            "priority": "medium",
            "status": "open",
            "reporter_email": "faculty@campus.edu",
            "assigned_to": "unassigned",
        },
        {
            "ticket_id": "CC-2026-005",
            "lab_id": "SEM-HALL-1",
            "issue_category": "projector",
            "description": "Main projector HDMI port flickers during slides",
            "priority": "low",
            "status": "resolved",
            "reporter_email": "faculty@campus.edu",
            "assigned_to": "labadmin@campus.edu",
        },
    ]

    for ticket_data in seed_tickets:
        exists = session.scalar(select(Ticket).where(Ticket.ticket_id == ticket_data["ticket_id"]))
        if not exists:
            session.add(Ticket(**ticket_data))
            counts["tickets"] += 1

    session.commit()
    return counts


def main() -> None:
    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = build_session_factory(engine)
    with session_factory() as session:
        counts = seed_database(session)
    print(f"Seed complete for {settings.database_url}: {counts}")


if __name__ == "__main__":
    main()
