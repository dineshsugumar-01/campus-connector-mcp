# MCP Fundamentals & Communication Flow

Answers to **Task 1** and **Task 5** written in plain words, grounded in the **Campus Connector** implementation.

---

## Task 1 — MCP Fundamentals

### 1. What is MCP and why is it useful?
The **Model Context Protocol (MCP)** is an open standard that defines a single, predictable way for AI applications to connect to external tools, databases, and services.

Before MCP, every AI app needed custom glue code for every tool or database ("N apps × M tools" integrations). With MCP, you build **one** MCP server (like Campus Connector) and any MCP-compatible host (MCP Inspector, Claude Desktop, VS Code, or a custom agent) can immediately discover and use its capabilities without rewriting integrations.

### 2. What are Host, Client, and Server?
- **Host:** The user-facing AI application or testing interface (for example, MCP Inspector or an AI assistant app). It owns the user interaction, security decisions, and LLM loop.
- **Client:** The protocol component running *inside* the Host. It maintains a 1:1 connection to a single MCP Server, sends requests, and receives structured responses.
- **Server:** A lightweight program (here, `src/campus_connector/mcp_server/server.py`) that exposes domain capabilities—campus schedules, equipment health, ticketing, and issue pattern analysis—over the MCP protocol.

### 3. What are MCP Tools, Resources, and Prompts?
- **Tools (actions/queries invoked by the model):** Executable functions with clear names, descriptions, and typed input schemas. In Campus Connector: `get_lab_schedule`, `get_equipment_status`, `search_tickets`, `create_maintenance_ticket`, `update_ticket_status`, and `get_issue_patterns`.
- **Resources (read-only context data):** URI-addressed data exposed to the host for reading rather than mutating state. In Campus Connector: `campus://labs` returns the campus laboratory directory as JSON.
- **Prompts (reusable workflow templates):** Pre-built instruction templates a user or host can select to guide a task. In Campus Connector: `triage_complaint(complaint)` guides an AI assistant through checking exams, equipment, duplicates, patterns, and creating a ticket.

### 4. How does an MCP client communicate with an MCP server?
They exchange **JSON-RPC 2.0** messages over a transport layer:
- **`stdio` (local transport):** The Host spawns the server as a subprocess and exchanges JSON-RPC lines over `stdin` / `stdout`. All application logs must go to **`stderr`** so they never corrupt protocol messages (handled in `core/logging.py`).
- **`streamable-http` (remote transport):** The client communicates with an HTTP endpoint supporting streaming responses, suitable for networked or containerized deployments.

Every session begins with an initialization handshake (`initialize` + `initialized`) where capabilities are negotiated before calling tools.

### 5. What is the difference between traditional API integration and MCP?

| Aspect | Traditional REST API Integration | Model Context Protocol (MCP) |
|---|---|---|
| **Primary consumer** | Custom application code written for one API | Any MCP-compatible AI host or agent |
| **Discovery** | Developer reads OpenAPI/docs and hardcodes calls | Client dynamically calls `tools/list` at runtime |
| **Integration cost** | One custom connector per AI app × service | Build one MCP server, reuse across hosts |
| **Standard primitives** | Free-form HTTP routes & verbs | Standardized **Tools**, **Resources**, and **Prompts** |
| **AI ergonomics** | App must manually wrap schemas & tool loops | Native JSON schemas & structured tool metadata |

In Campus Connector, **FastAPI** exposes a traditional REST API for web dashboards and scripts, while **MCPServer** exposes the same shared `core/services.py` functions through the standardized MCP protocol.

---

## Task 5 — Step-by-Step Execution Process

Here is exactly what happens when a client executes a tool such as `get_equipment_status(lab_id="AI-LAB")`:

1. **Client connects to the server**
   In `stdio` mode, the Host launches `.venv/bin/python -m campus_connector.mcp_server.server --transport stdio`. The MCP Client opens pipes to the server's `stdin` and `stdout` and sends an `initialize` JSON-RPC request. The server replies with its name (`Campus Connector`), protocol version, and capabilities (`tools`, `resources`, `prompts`).

2. **Client discovers available tools**
   The client sends a `tools/list` request. The `MCPServer` instance inspects the registered `@mcp.tool()` functions, builds JSON Schemas from their Python type hints and docstrings, and returns metadata for all 6 tools.

3. **Tool is selected and executed**
   The user (in MCP Inspector) or an LLM (in an AI Host) picks a tool and arguments—for example, `get_equipment_status` with `{"lab_id": "AI-LAB"}`. The client sends a `tools/call` JSON-RPC request containing the tool name and validated arguments.

4. **Server processes the request**
   Inside `mcp_server/server.py`:
   - A database session is opened from the SQLAlchemy session factory.
   - The caller identity (`Actor`) is resolved from `CAMPUS_API_KEY` or `CAMPUS_USER_EMAIL`.
   - `core/services.py` checks RBAC via `require_permission(actor, "equipment:read")`.
   - Input is normalized and validated; the ORM queries PostgreSQL/SQLite for `AI-LAB` equipment.
   - Mutations (like `create_maintenance_ticket` and `update_ticket_status`) also write an entry to `audit_logs`.
   - Domain errors (`NotFoundError`, `ValidationError`, `AuthorizationError`) are caught and converted into clean JSON instead of leaking raw tracebacks.

5. **Server returns the result**
   The server wraps the JSON response in a `CallToolResult` (`TextContent`) and sends the JSON-RPC response back over `stdout` (or HTTP). The client parses it and displays it to the user—or feeds it back into the LLM so the model can reason about the next tool call.

See the matching architecture diagrams in [architecture.md](architecture.md).
