# Campus Connector — Tools, Resources, Prompts & API Reference

All MCP tools return a consistent JSON envelope so clients can handle success and errors predictably:

**Success:**
```json
{
  "ok": true,
  "data": { ... }
}
```

**Error (validation, missing entity, RBAC denial):**
```json
{
  "ok": false,
  "error_code": "NOT_FOUND | VALIDATION_ERROR | UNAUTHENTICATED | FORBIDDEN",
  "error": "Clear human-readable message"
}
```

---

## 1. MCP Tools

### `get_lab_schedule`
- **Purpose:** Fetch upcoming classes and examinations for a laboratory to determine urgency.
- **Permission required:** `schedule:read` (all roles)
- **Parameters:**
  - `lab_id` (`string`, required) — Lab code, case-insensitive (e.g., `AI-LAB`, `NET-LAB`, `IOT-LAB`, `SEM-HALL-1`).
- **Output:** Lab summary, `has_upcoming_exam` boolean, and ordered list of timetable entries.
- **Error handling:** Empty `lab_id` → `VALIDATION_ERROR`; unknown lab → `NOT_FOUND` (lists available labs).

### `get_equipment_status`
- **Purpose:** Show total, working, and faulty counts for lab hardware (PCs, Wi-Fi APs, projectors).
- **Permission required:** `equipment:read` (all roles)
- **Parameters:**
  - `lab_id` (`string`, required) — Lab identifier.
- **Output:** Lab summary, `total_faulty_items`, and per-item equipment rows with notes.
- **Error handling:** Empty or unknown `lab_id` returns structured `VALIDATION_ERROR` / `NOT_FOUND`.

### `search_tickets`
- **Purpose:** Find existing or duplicate complaints and inspect resolution status.
- **Permission required:** `ticket:read` (all roles)
- **Parameters:**
  - `lab_id` (`string`, optional) — Filter by laboratory code.
  - `status` (`string`, optional) — One of `open`, `in_progress`, `resolved`, `closed`.
  - `keyword` (`string`, optional) — Case-insensitive match against description or category.
- **Output:** `count` and matching ticket records ordered newest first.
- **Error handling:** Invalid `status` or unknown `lab_id` returns structured error JSON.

### `create_maintenance_ticket`
- **Purpose:** Validate and register a new maintenance ticket. Automatically escalates `low`/`medium` priority to `high` if an exam is scheduled in the lab, links similar open tickets, and writes an audit log entry.
- **Permission required:** `ticket:create` (all roles)
- **Parameters:**
  - `lab_id` (`string`, required) — Valid lab code.
  - `description` (`string`, required, 5–500 chars) — Clear description of the problem.
  - `issue_category` (`string`, optional, default `"hardware"`) — `hardware`, `network`, `projector`, `software`, `facility`, `other`.
  - `priority` (`string`, optional, default `"medium"`) — `low`, `medium`, `high`, `critical`.
- **Output:** Created ticket object (`CC-2026-XXX`), `auto_escalated_for_exam`, `upcoming_exam`, and `similar_open_tickets`.
- **Error handling:** Short descriptions, invalid category/priority, or unknown lab return `VALIDATION_ERROR` / `NOT_FOUND`.

### `update_ticket_status`
- **Purpose:** Advance ticket lifecycle (`open` → `in_progress` → `resolved` → `closed`) and optionally assign an owner. Writes an audit log entry.
- **Permission required:** `ticket:update` (`lab_admin`, `admin` only)
- **Parameters:**
  - `ticket_id` (`string`, required) — e.g., `CC-2026-001`.
  - `status` (`string`, required) — Target status enum.
  - `assigned_to` (`string`, optional) — Assignee email.
- **Output:** Updated ticket record.
- **Error handling:** Unauthorized role → `FORBIDDEN`; missing ticket → `NOT_FOUND`; bad status → `VALIDATION_ERROR`.

### `get_issue_patterns` (Campus Problem Intelligence)
- **Purpose:** Group active (`open` / `in_progress`) complaints to detect repeated lab faults and campus-wide shared infrastructure problems, returning actionable preventive recommendations.
- **Permission required:** `pattern:read` (`faculty`, `lab_admin`, `admin`)
- **Parameters:**
  - `min_count` (`integer`, optional, default `2`, must be `>= 2`) — Minimum complaints required to flag a pattern.
- **Output:** `count` and list of detected patterns (`scope`, `category`, `affected_labs`, `ticket_count`, `ticket_ids`, `recommendation`).
- **Error handling:** Student role → `FORBIDDEN`; `min_count < 2` → `VALIDATION_ERROR`.

---

## 2. MCP Resource & Prompt

| Kind | Identifier | Description |
|---|---|---|
| Resource | `campus://labs` | Read-only JSON directory of all campus labs, buildings, departments, and capacities. |
| Prompt | `triage_complaint(complaint)` | Reusable prompt template guiding an AI host through schedule, equipment, duplicate, pattern, and ticketing steps. |

---

## 3. FastAPI REST Mapping

| Method | Endpoint | Auth / Role | Maps To |
|---|---|---|---|
| `GET` | `/health` | Public | DB connectivity probe |
| `GET` | `/api/v1/labs` | Public | `list_labs` |
| `GET` | `/api/v1/labs/{lab_id}/schedule` | `schedule:read` | `get_lab_schedule` |
| `GET` | `/api/v1/labs/{lab_id}/equipment` | `equipment:read` | `get_equipment_status` |
| `GET` | `/api/v1/tickets` | `ticket:read` | `search_tickets` |
| `POST` | `/api/v1/tickets` | `ticket:create` | `create_maintenance_ticket` |
| `PATCH` | `/api/v1/tickets/{ticket_id}` | `ticket:update` | `update_ticket_status` |
| `GET` | `/api/v1/patterns` | `pattern:read` | `get_issue_patterns` |
| `GET` | `/api/v1/audit-logs` | `audit:read` (`admin`) | `list_audit_logs` |
| `POST` | `/api/v1/ask` | Valid API key | Optional LLM tool-calling orchestrator |
