"""Simple, auditable Role-Based Access Control (RBAC) policy."""

import hashlib
import hmac
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from campus_connector.core.errors import AuthenticationError, AuthorizationError
from campus_connector.db.models import User

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "student": {
        "schedule:read",
        "equipment:read",
        "ticket:read",
        "ticket:create",
    },
    "faculty": {
        "schedule:read",
        "equipment:read",
        "ticket:read",
        "ticket:create",
        "pattern:read",
    },
    "lab_admin": {
        "schedule:read",
        "equipment:read",
        "ticket:read",
        "ticket:create",
        "ticket:update",
        "pattern:read",
    },
    "admin": {
        "schedule:read",
        "equipment:read",
        "ticket:read",
        "ticket:create",
        "ticket:update",
        "pattern:read",
        "audit:read",
    },
}


@dataclass(frozen=True)
class Actor:
    """Authenticated caller identity passed into domain services."""

    email: str
    name: str
    role: str
    department: str


def hash_api_key(raw_key: str) -> str:
    """Hash an API key using SHA-256 before storing or comparing."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def verify_api_key(raw_key: str, stored_hash: str) -> bool:
    """Constant-time API key hash comparison."""
    return hmac.compare_digest(hash_api_key(raw_key), stored_hash)


def has_permission(role: str, permission: str) -> bool:
    """Check whether a role grants the given permission."""
    return permission in ROLE_PERMISSIONS.get(role, set())


def require_permission(actor: Actor, permission: str) -> None:
    """Raise AuthorizationError if the actor lacks the required permission."""
    if not has_permission(actor.role, permission):
        raise AuthorizationError(
            f"Role '{actor.role}' is not allowed to perform '{permission}'."
        )


def resolve_actor_by_api_key(session: Session, raw_key: str | None) -> Actor:
    """Authenticate an actor from a raw API key header or config value."""
    if not raw_key or not raw_key.strip():
        raise AuthenticationError("Missing API key. Provide a valid X-API-Key.")

    key_hash = hash_api_key(raw_key.strip())
    user = session.scalar(
        select(User).where(User.api_key_hash == key_hash, User.is_active.is_(True))
    )
    if not user:
        raise AuthenticationError("Invalid or inactive API key.")

    return Actor(
        email=user.email,
        name=user.name,
        role=user.role,
        department=user.department,
    )


def resolve_actor_by_email(session: Session, email: str) -> Actor:
    """Resolve an active actor by email (used for configured local stdio MCP sessions)."""
    user = session.scalar(
        select(User).where(User.email == email.strip().lower(), User.is_active.is_(True))
    )
    if not user:
        raise AuthenticationError(f"Configured MCP user '{email}' not found or inactive.")

    return Actor(
        email=user.email,
        name=user.name,
        role=user.role,
        department=user.department,
    )
