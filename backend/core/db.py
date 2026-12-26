"""Database engine, declarative base and shared column types."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Any

from sqlalchemy import DateTime, Engine, MetaData, Numeric, Uuid, create_engine, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from backend.core.config import get_settings

Money = Annotated[Decimal, mapped_column(Numeric(38, 18))]
JsonDict = Annotated[dict[str, Any], mapped_column(JSONB)]
JsonList = Annotated[list[Any], mapped_column(JSONB)]


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True), uuid.UUID: Uuid}


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())


class UpdatedMixin:
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.clock_timestamp(), onupdate=func.clock_timestamp()
    )


# Requests worked on at once (see api/admission.py). Fewer than the 40 threads of the web server.
NORMAL_REQUESTS, SLOW_REQUESTS = 16, 4


@lru_cache
def get_engine() -> Engine:
    # A request may need a second connection to store market data while its own transaction is open.
    most = 2 * (NORMAL_REQUESTS + SLOW_REQUESTS) + 2
    return create_engine(
        get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=most - 10, pool_timeout=10
    )


@lru_cache
def session_factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Request-scoped session. Services flush; the request commits once, or rolls back on error."""
    with session_factory()() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
