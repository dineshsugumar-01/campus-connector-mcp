"""Pydantic v2 schemas for clean validation across MCP, FastAPI, and services."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IssueCategory = Literal["hardware", "network", "projector", "software", "facility", "other"]
TicketPriority = Literal["low", "medium", "high", "critical"]
TicketStatus = Literal["open", "in_progress", "resolved", "closed"]


class LabSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    lab_id: str
    name: str
    building: str
    department: str
    capacity: int


class ScheduleEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    lab_id: str
    event_date: str
    time_slot: str
    course_or_event: str
    is_exam: bool


class EquipmentItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    lab_id: str
    item_type: str
    total_count: int
    working_count: int
    faulty_count: int
    notes: str


class TicketCreateInput(BaseModel):
    lab_id: str = Field(..., min_length=2, max_length=32, description="Lab identifier, e.g. AI-LAB")
    issue_category: IssueCategory = Field(
        default="hardware",
        description="Category: hardware, network, projector, software, facility, other",
    )
    description: str = Field(
        ..., min_length=5, max_length=500, description="Clear description of the campus issue"
    )
    priority: TicketPriority = Field(
        default="medium",
        description="Urgency level: low, medium, high, critical",
    )


class TicketUpdateInput(BaseModel):
    status: TicketStatus = Field(..., description="New status: open, in_progress, resolved, closed")
    assigned_to: str | None = Field(
        default=None, max_length=120, description="Optional assignee email"
    )


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticket_id: str
    lab_id: str
    issue_category: str
    description: str
    priority: str
    status: str
    reporter_email: str
    assigned_to: str
    created_at: str
    updated_at: str


class IssuePatternOut(BaseModel):
    scope: Literal["lab_and_category", "campus_wide_category"]
    category: str
    lab_id: str | None = None
    affected_labs: list[str]
    ticket_count: int
    ticket_ids: list[str]
    recommendation: str


class AuditLogOut(BaseModel):
    id: int
    actor_email: str
    actor_role: str
    action: str
    target_type: str
    target_id: str
    details: str
    created_at: str
