# Errors & Blockers Encountered

This log documents real technical issues encountered while building and verifying **Campus Connector** and how each was resolved.

---

## 1. MCP Python SDK v2 Breaking Change (`FastMCP` → `MCPServer`)
- **Symptom:** Installing `mcp>=1.2.0` pulled `mcp==2.4.1`, and importing `from mcp.server.fastmcp import FastMCP` raised:
  ```text
  ModuleNotFoundError: No module named 'mcp.server.fastmcp'. This is mcp 2.x, where FastMCP was renamed to MCPServer (from mcp.server.mcpserver import MCPServer)
  ```
- **Root Cause:** Most online tutorials still show MCP Python SDK v1 (`FastMCP`), whereas v2 renamed the class and updated constructor/result types (`CallToolResult.content[0].text` instead of returning a tuple).
- **Fix:** Migrated cleanly to **MCP Python SDK v2** (`from mcp.server.mcpserver import MCPServer`), moved `host`/`port` options from the constructor to `mcp.run(transport="streamable-http", host=..., port=...)`, pinned `mcp>=2.0.0` in `pyproject.toml` and `requirements.txt`, and updated `tests/test_tools.py` to inspect `result.content[0].text`.

## 2. Keeping `stdout` Pure for `stdio` Transport
- **Symptom / Risk:** Any plain `print()` or default logging handler writing to `stdout` breaks JSON-RPC framing in `stdio` MCP sessions.
- **Fix:** Configured a structured JSON logger in `src/campus_connector/core/logging.py` that writes exclusively to **`sys.stderr`**, and verified end-to-end communication with a real `stdio_client` + `ClientSession` handshake.

## 3. Ruff Line-Length Lint Warnings (`E501`)
- **Symptom:** Initial `ruff check src tests` flagged 2 lines over 100 characters in `src/campus_connector/core/services.py` (lines 238 and 299).
- **Fix:** Wrapped both lines cleanly and re-ran `ruff check src tests` until it reported `All checks passed!`.

## 4. Network Restrictions During Package Installation
- **Symptom:** Initial `uv pip install` failed inside an offline sandbox with a `403 Forbidden` response from PyPI.
- **Fix:** Re-ran the dependency installation step with network access enabled; resolved and installed all 50 packages cleanly inside `.venv`.

## 5. Manual Follow-Up Remaining: MCP Inspector Screenshots
- **Note:** Automated tests verified both direct `MCPServer` calls and a live `stdio_client` JSON-RPC handshake. Visual UI screenshots of **MCP Inspector** tool discovery and execution should be captured manually by running:
  ```bash
  npx @modelcontextprotocol/inspector .venv/bin/python -m campus_connector.mcp_server.server --transport stdio
  ```
  and saving the PNGs inside `screenshots/`.
