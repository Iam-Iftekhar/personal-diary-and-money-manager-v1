"""ORM mappings for tasks.

The tables come from the Phase 1 baseline migration; no DDL is generated here.
Two rules from the architecture are expressed by the schema rather than by a
service:

* ``overdue`` is never stored — it is ``due_at < now AND status = 'pending'``,
  so no nightly job has to mutate rows and a clock change cannot leave a flag
  stale;
* a task category is a tenant row of its own, so a category from another
  notebook cannot be attached even by a hand-written INSERT.
"""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

UUID_PK = Uuid(as_uuid=True)
TIMESTAMP = DateTime(timezone=True)

TASK_PRIORITY = ENUM(
    "low", "normal", "high", "urgent", name="task_priority", create_type=False
)
TASK_STATUS = ENUM("pending", "completed", name="task_status", create_type=False)


class TaskCategory(Base):
    __tablename__ = "task_categories"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="task_categories_id_user_unique"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(60))
    color: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (UniqueConstraint("id", "user_id", name="tasks_id_user_unique"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(TASK_PRIORITY, server_default=text("'normal'"))
    status: Mapped[str] = mapped_column(TASK_STATUS, server_default=text("'pending'"))
    due_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    remind_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    completed_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID_PK, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


__all__ = ["Task", "TaskCategory"]
