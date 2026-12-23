# Campus Connector — MCP Campus Operations Intelligence System

**Campus Connector** is a clean, production-structured Model Context Protocol (MCP) application that turns fragmented campus maintenance complaints into coordinated, auditable operations.

Instead of scattering issues across WhatsApp groups, Google Forms, emails, and spreadsheets, Campus Connector connects AI hosts (MCP Inspector, desktop AI clients, or an optional local LLM) and REST clients (FastAPI) to a single validated campus data layer backed by **PostgreSQL** (with SQLite supported for instant local testing), **RBAC**, and **audit logging**.

---

## 1. Use Case Description & Purpose

### The Real-World Problem
In a typical college with thousands of students, hundreds of faculty members, and dozens of labs:
- Broken computers, Wi-Fi outages, and projector faults are reported informally across disconnected channels.
- Lab schedules (such as tomorrow's practical exam) are not checked alongside hardware complaints.
- Duplicate complaints pile up with no visibility into recurring root causes across labs.

### How Campus Connector & MCP Solve It
Consider the scenario:
> *"My AI lab has 10 computers that are not working. We have a practical examination tomorrow. Can you help?"*

Through standardized MCP tools, any MCP-compatible client can:
1. Check `get_lab_schedule("AI-LAB")` — discovers **AI Practical Examination** tomorrow.
2. Check `get_equipment_status("AI-LAB")` — confirms **10 faulty desktop PCs**.
3. Check `search_tickets(lab_id="AI-LAB", status="open")` — finds existing similar complaint `CC-2026-001`.
4. Run `get_issue_patterns()` — flags repeated hardware faults in `AI-LAB` and a campus-wide Wi-Fi pattern across `NET-LAB` and `IOT-LAB` (**Campus Problem Intelligence**).
5. Call `create_maintenance_ticket(...)` — auto-escalates priority to `high` because of the exam, links similar open tickets, assigns to the lab admin, and writes an audit log entry.

### Why MCP Fits
MCP decouples the **reasoning layer (LLM / AI Host)** from the **campus execution layer (database, RBAC, ticketing logic)**. Instead of writing custom integration code for every AI client, one MCP server exposes self-describing tools, resources, and prompts over a standard JSON-RPC protocol.

---

## 2. Architecture Overview

Both the **MCP server** (`mcp_server/server.py`) and the **FastAPI REST gateway** (`api/main.py`) are thin adapters over one shared `core/` layer. See full diagrams in [docs/architecture.md](docs/architecture.md).

```text
src/campus_connector/
├── config.py              # Typed Pydantic Settings (.env loader)
├── db/
│   ├── base.py            # SQLAlchemy 2.0 engine & session management (PostgreSQL / SQLite)
│   ├── models.py          # User, Lab, TimetableEntry, EquipmentStatus, Ticket, AuditLog
│   └── seed.py            # Idempotent demo data seeder
├── core/
│   ├── errors.py          # Domain exception hierarchy (401/403/404/422/502)
│   ├── logging.py         # Structured JSON logs written to stderr (safe for stdio MCP)
│   ├── rbac.py            # Role → permission matrix & SHA-256 API key auth
│   ├── schemas.py         # Pydantic v2 input/output validation models
│   └── services.py        # Shared business logic + exam escalation + pattern detection
├── mcp_server/
│   └── server.py          # Official MCP Python SDK v2 (MCPServer): 6 tools, 1 resource, 1 prompt
├── api/
│   ├── deps.py            # DB session & X-API-Key RBAC dependency
│   └── main.py            # FastAPI endpoints + /health probe
└── llm/
    └── client.py          # Optional OpenAI-compatible LLM adapter (e.g. Ollama qwen2.5:7b)
```

---

## 3. Environment Setup & Installation

### Prerequisites
- Python **3.10+** (tested on Python **3.12**)
- `uv` (recommended) or `pip`
- Optional: Docker Desktop (for PostgreSQL via `docker-compose.yml`)
- Optional: Node.js (`npx`) for launching MCP Inspector

### Local Python Setup
```bash
git clone <your-repo-url>
cd campus-connector-mcp

# Option A: using uv (recommended)
uv venv .venv --python 3.12
source .venv/bin/activate
uv pip install -e ".[dev]"

# Option B: standard venv + pip
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

Copy environment template if you want custom settings:
```bash
cp .env.example .env
```
By default (without `.env`), the app uses a local SQLite database (`./data/campus_connector.db`) and auto-seeds demo data on first start so setup takes seconds.

### PostgreSQL Setup (Production Mode via Docker Compose)
```bash
docker compose up --build -d
```
This starts:
- **PostgreSQL 16** on `localhost:5432`
- **FastAPI** on `http://localhost:8000` (Swagger UI at `/docs`, health probe at `/health`)

---

## 4. Running & Testing

### Seed the Database Manually (Optional / Idempotent)
```bash
python -m campus_connector.db.seed
```

### Run the MCP Server
```bash
# Default stdio transport (for MCP Inspector & desktop AI clients)
python -m campus_connector.mcp_server.server --transport stdio

# Optional streamable HTTP transport
python -m campus_connector.mcp_server.server --transport streamable-http
```

### Connect with MCP Inspector (Task 4)
```bash
npx @modelcontextprotocol/inspector \
  .venv/bin/python -m campus_connector.mcp_server.server --transport stdio
```
In the Inspector UI:
1. Click **Connect** and open **Tools** to verify all 6 tools are discovered.
2. Open **Resources** to inspect `campus://labs` and **Prompts** to inspect `triage_complaint`.
3. Execute tools with both **valid** inputs (e.g., `lab_id="AI-LAB"`) and **invalid** inputs (e.g., `lab_id="NOPE"` or `status="invalid"`).
4. Save screenshots into the `screenshots/` directory.

### Run FastAPI Locally
```bash
uvicorn campus_connector.api.main:app --reload
```

### Run Lint & Automated Tests
```bash
ruff check src tests
pytest
```

### Demo RBAC Users (Local Testing Only)
API keys are stored only as **SHA-256 hashes** in the `users` table:

| Email | Role | Demo API Key (`X-API-Key`) | Key Permissions |
|---|---|---|---|
| `student@campus.edu` | `student` | `cc-student-demo-key` | Read schedule/equipment/tickets, create ticket |
| `faculty@campus.edu` | `faculty` | `cc-faculty-demo-key` | Student + view issue patterns |
| `labadmin@campus.edu` | `lab_admin` | `cc-labadmin-demo-key` | Faculty + update ticket status/assignee |
| `admin@campus.edu` | `admin` | `cc-admin-demo-key` | Full access including audit logs |

### Optional Local LLM Integration (`Qwen2.5:7B` via Ollama)
Set these variables in `.env`:
```env
LLM_ENABLED=true
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5:7b
LLM_API_KEY=ollama
```
Then send a natural-language request to `POST /api/v1/ask` with an `X-API-Key` header.

---

## 5. Assignment Deliverables Index

| # | Deliverable | Location |
|---|---|---|
| 1 | Complete source code | `src/campus_connector/` & `tests/test_tools.py` |
| 2 | README with setup instructions | `README.md` |
| 3 | Description & purpose of selected use case | Section 1 above |
| 4 | MCP architecture diagram | [docs/architecture.md](docs/architecture.md) |
| 5 | Documentation of implemented tools | [docs/tools.md](docs/tools.md) |
| 6 | Screenshots of tool discovery & execution | `screenshots/` (capture via MCP Inspector) |
| 7 | Answers to MCP fundamentals questions | [docs/fundamentals.md](docs/fundamentals.md) |
| + | Errors & blockers encountered | [docs/blockers.md](docs/blockers.md) |

## References
- Official Model Context Protocol documentation: https://modelcontextprotocol.io/
- Official MCP Python SDK v2 migration guide: https://py.sdk.modelcontextprotocol.io/v2/migration/
