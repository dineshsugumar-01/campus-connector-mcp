# Campus Connector — Architecture Diagrams

## 1. Simple MCP Architecture (Host, Client, Server)

This diagram shows the core MCP relationship required by Task 5:

```mermaid
flowchart LR
    U["Student / Faculty / Tester"] --> H["Host (MCP Inspector or AI Desktop App)"]
    H --> C["MCP Client (Protocol Layer)"]
    C <-->|"JSON-RPC 2.0 (stdio / streamable-http)"| S["Campus Connector MCP Server (Python + MCP SDK v2)"]
    S <--> DB[("PostgreSQL / SQLite")]
```

- **Host:** Manages the user interface, approvals, and optional LLM reasoning.
- **Client:** Speaks JSON-RPC 2.0 with the server (`initialize`, `tools/list`, `tools/call`, `resources/list`, `prompts/list`).
- **Server:** Exposes Campus Connector's tools, resource, and prompt using `MCPServer`.
- **Database:** Persists users, labs, timetables, equipment status, tickets, and audit logs.

---

## 2. Full Production-Structured Architecture

Both **MCP** and **FastAPI** act as thin adapters over the same shared `core/` service layer — zero duplicated business logic:

```mermaid
flowchart TB
    subgraph Clients["Clients & Hosts"]
        INSP["MCP Inspector / AI Host"]
        WEB["REST / Dashboard Client"]
    end

    subgraph Adapters["Thin Protocol Adapters"]
        MCP["mcp_server/server.py (MCPServer: stdio / HTTP)"]
        API["api/main.py (FastAPI + /health + X-API-Key)"]
        LLM["llm/client.py (Optional Ollama / Qwen2.5:7B)"]
    end

    subgraph Core["Shared Core Layer"]
        CFG["config.py (Pydantic Settings)"]
        RBAC["core/rbac.py (SHA-256 keys + role permissions)"]
        VAL["core/schemas.py (Pydantic v2 validation)"]
        SVC["core/services.py (Business logic + pattern detection)"]
        LOG["core/logging.py (Structured JSON logs to stderr)"]
    end

    subgraph Data["Persistence"]
        ORM["db/models.py (SQLAlchemy 2.0)"]
        PG[("PostgreSQL 16 (Docker Compose) / SQLite (tests)")]
    end

    INSP <-->|"JSON-RPC 2.0"| MCP
    WEB <-->|"HTTPS / REST JSON"| API
    API -.->|"POST /api/v1/ask"| LLM
    MCP --> SVC
    API --> SVC
    LLM --> SVC
    SVC --> RBAC
    SVC --> VAL
    SVC --> ORM
    ORM <--> PG
    CFG -.-> MCP
    CFG -.-> API
    LOG -.-> MCP
    LOG -.-> API
```

---

## 3. Request Sequence (Example: AI Lab Broken Computers)

```mermaid
sequenceDiagram
    actor Student
    participant Host as Host / MCP Client
    participant Server as Campus Connector MCP Server
    participant RBAC as RBAC + Core Services
    participant DB as PostgreSQL / SQLite

    Student->>Host: "10 AI Lab PCs broken, exam tomorrow"
    Host->>Server: initialize
    Server-->>Host: capabilities (tools, resources, prompts)
    Host->>Server: tools/list
    Server-->>Host: 6 tool schemas
    Host->>Server: tools/call get_lab_schedule("AI-LAB")
    Server->>RBAC: check schedule:read
    RBAC->>DB: query labs & timetable
    DB-->>Server: AI Practical Examination tomorrow
    Server-->>Host: ok=true, has_upcoming_exam=true
    Host->>Server: tools/call get_equipment_status("AI-LAB")
    Server-->>Host: ok=true, total_faulty_items=10
    Host->>Server: tools/call search_tickets(lab_id="AI-LAB", status="open")
    Server-->>Host: ok=true, found CC-2026-001
    Host->>Server: tools/call create_maintenance_ticket(...)
    Server->>RBAC: check ticket:create + auto-escalate + audit log
    RBAC->>DB: insert ticket & audit_log
    DB-->>Server: CC-2026-006 (priority=high)
    Server-->>Host: ok=true, auto_escalated_for_exam=true
    Host-->>Student: Ticket registered, exam flagged, duplicates linked
```
