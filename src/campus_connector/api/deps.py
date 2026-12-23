"""FastAPI dependencies for database sessions and API-key RBAC authentication."""

from collections.abc import Generator

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from campus_connector.core.rbac import Actor, resolve_actor_by_api_key


def get_db(request: Request) -> Generator[Session, None, None]:
    """Yield a database session from the app's configured session factory."""
    session_factory = request.app.state.session_factory
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_current_actor(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    session: Session = Depends(get_db),
) -> Actor:
    """Authenticate caller from the X-API-Key header."""
    return resolve_actor_by_api_key(session, x_api_key)
