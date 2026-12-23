"""Optional OpenAI-compatible LLM adapter (e.g., local Ollama Qwen2.5:7B)."""

import json
import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session

from campus_connector.config import Settings
from campus_connector.core import services
from campus_connector.core.errors import CampusError, ExternalServiceError
from campus_connector.core.rbac import Actor

logger = logging.getLogger("campus_connector.llm")

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_lab_schedule",
            "description": "Fetch upcoming classes and exams for a campus lab.",
            "parameters": {
                "type": "object",
                "properties": {"lab_id": {"type": "string"}},
                "required": ["lab_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_equipment_status",
            "description": "Check working and faulty equipment counts for a lab.",
            "parameters": {
                "type": "object",
                "properties": {"lab_id": {"type": "string"}},
                "required": ["lab_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_tickets",
            "description": "Search maintenance tickets by lab_id, status, or keyword.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lab_id": {"type": "string"},
                    "status": {"type": "string"},
                    "keyword": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_maintenance_ticket",
            "description": "Register a new campus maintenance ticket.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lab_id": {"type": "string"},
                    "issue_category": {"type": "string"},
                    "description": {"type": "string"},
                    "priority": {"type": "string"},
                },
                "required": ["lab_id", "description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_issue_patterns",
            "description": "Detect repeated active complaint patterns across labs.",
            "parameters": {
                "type": "object",
                "properties": {"min_count": {"type": "integer", "default": 2}},
            },
        },
    },
]


def _dispatch_tool(
    session: Session,
    actor: Actor,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Execute one domain service tool under the caller's RBAC identity."""
    try:
        if name == "get_lab_schedule":
            return services.get_lab_schedule(session, actor, arguments["lab_id"])
        if name == "get_equipment_status":
            return services.get_equipment_status(session, actor, arguments["lab_id"])
        if name == "search_tickets":
            tickets = services.search_tickets(
                session,
                actor,
                lab_id=arguments.get("lab_id"),
                status=arguments.get("status"),
                keyword=arguments.get("keyword"),
            )
            return {"count": len(tickets), "tickets": [t.model_dump() for t in tickets]}
        if name == "create_maintenance_ticket":
            return services.create_maintenance_ticket(session, actor, arguments)
        if name == "get_issue_patterns":
            patterns = services.get_issue_patterns(
                session, actor, min_count=int(arguments.get("min_count", 2))
            )
            return {"count": len(patterns), "patterns": [p.model_dump() for p in patterns]}
        return {"error": f"Unknown tool: {name}"}
    except CampusError as exc:
        return {"error_code": exc.code, "error": exc.message}


class LLMOrchestrator:
    """Minimal tool-calling loop over any OpenAI-compatible chat completions API."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def ask(self, session: Session, actor: Actor, prompt: str) -> dict[str, Any]:
        if not self.settings.llm_enabled:
            raise ExternalServiceError(
                "LLM integration is disabled. Set LLM_ENABLED=true and configure "
                "LLM_BASE_URL/LLM_MODEL (for example Ollama qwen2.5:7b)."
            )

        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "You are Campus Connector, an operations assistant. Use tools to check "
                    "schedules, equipment, existing tickets, and patterns before answering."
                ),
            },
            {"role": "user", "content": prompt},
        ]
        tools_called: list[str] = []
        endpoint = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }

        try:
            with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                for _ in range(4):
                    response = client.post(
                        endpoint,
                        headers=headers,
                        json={
                            "model": self.settings.llm_model,
                            "messages": messages,
                            "tools": TOOL_DEFINITIONS,
                            "tool_choice": "auto",
                        },
                    )
                    response.raise_for_status()
                    message = response.json()["choices"][0]["message"]
                    tool_calls = message.get("tool_calls") or []
                    if not tool_calls:
                        return {
                            "answer": message.get("content", ""),
                            "model": self.settings.llm_model,
                            "tools_called": tools_called,
                        }

                    messages.append(message)
                    for call in tool_calls:
                        fn = call["function"]
                        tool_name = fn["name"]
                        raw_args = fn.get("arguments") or "{}"
                        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                        tools_called.append(tool_name)
                        result = _dispatch_tool(session, actor, tool_name, args)
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": call["id"],
                                "content": json.dumps(result),
                            }
                        )
        except httpx.HTTPError as exc:
            logger.warning("LLM request failed: %s", exc)
            raise ExternalServiceError(f"Failed to reach LLM endpoint: {exc}") from exc

        return {
            "answer": "Reached maximum tool-calling steps before finalizing response.",
            "model": self.settings.llm_model,
            "tools_called": tools_called,
        }
