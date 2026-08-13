from datetime import datetime, timezone

from sqlalchemy import DateTime, MetaData
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import JSON, TypeDecorator

from app.database.session import NAMING_CONVENTION


class BaseModel(DeclarativeBase):
    """Declarative base for new tables with deterministic constraint names."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class TimestampMixin:
    created_at = DateTime(timezone=True)
    updated_at = DateTime(timezone=True)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JSONType(TypeDecorator):
    """Portable JSON column: JSONB on PostgreSQL, JSON elsewhere.

    The new memory/profile tables use plain JSON text on SQLite and JSONB on
    PostgreSQL so ``SELECT ... WHERE data @> ...`` style queries remain possible
    when the backend moves to PostgreSQL (Sprint 9).
    """

    impl = JSON

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import JSONB

            return dialect.type_descriptor(JSONB())
        return dialect.type_descriptor(JSON())