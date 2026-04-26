"""
base.py — SQLAlchemy 2.0 declarative base, mixins, and serialization support.

Provides the shared foundation for all ORM models in the Agent2TheWorld platform:
- DeclarativeBase with naming conventions
- UUIDMixin for UUID primary keys
- TimestampMixin for created_at / updated_at
- SoftDeleteMixin for logical deletes
- to_dict() JSON serialization
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, MetaData, func, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


# ── Naming convention for constraints (Alembic-friendly) ─────────────────────
convention = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base shared by every model in the platform."""

    metadata = MetaData(naming_convention=convention)

    # ── JSON serialization ───────────────────────────────────────────────
    def to_dict(self, *, exclude: set[str] | None = None) -> dict[str, Any]:
        """Return a plain dict of all mapped columns, suitable for JSON responses.

        * UUID values are coerced to ``str``.
        * ``datetime`` values are formatted as ISO-8601 strings.
        * Columns listed in *exclude* are omitted.
        """
        exclude = exclude or set()
        result: dict[str, Any] = {}
        for col in self.__table__.columns:
            if col.key in exclude:
                continue
            value = getattr(self, col.key)
            if isinstance(value, uuid.UUID):
                value = str(value)
            elif isinstance(value, datetime):
                value = value.isoformat()
            result[col.key] = value
        return result

    def __repr__(self) -> str:  # pragma: no cover
        cls = type(self).__name__
        pk_cols = [c.key for c in self.__table__.primary_key.columns]
        pk_vals = ", ".join(f"{k}={getattr(self, k)!r}" for k in pk_cols)
        return f"<{cls}({pk_vals})>"


# ── Mixins ───────────────────────────────────────────────────────────────────


class UUIDMixin:
    """Adds a UUID primary key column with a server-side default."""

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


class TimestampMixin:
    """Adds ``created_at`` and ``updated_at`` columns with automatic timestamps."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class SoftDeleteMixin:
    """Adds a nullable ``deleted_at`` timestamp for soft-delete support."""

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
