"""SQLAlchemy 2.0 engine, session factory, and declarative base."""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """Base class for all ORM models."""


def create_db_engine(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine for PostgreSQL or SQLite."""
    if database_url.startswith("sqlite"):
        if database_url == "sqlite:///:memory:":
            return create_engine(
                database_url,
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
                future=True,
            )
        # Ensure parent folder exists for file-backed SQLite databases.
        raw_path = database_url.replace("sqlite:///", "", 1)
        if raw_path and raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            future=True,
        )

    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Build a session factory bound to the given engine."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Create database tables if they do not exist."""
    from campus_connector.db import models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def check_db_connection(session: Session) -> bool:
    """Verify database connectivity with a lightweight query."""
    session.execute(text("SELECT 1"))
    return True


def session_scope(
    session_factory: sessionmaker[Session],
) -> Generator[Session, None, None]:
    """Yield a database session and guarantee cleanup."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
