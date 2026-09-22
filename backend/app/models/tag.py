"""Tag model and the event<->tag association table."""

import uuid

from sqlalchemy import Column, ForeignKey, String, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

event_tag = Table(
    "event_tags",
    Base.metadata,
    Column("event_id", ForeignKey("events.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(64))
    color: Mapped[str] = mapped_column(String(16), default="#888888")
    # Optional 'people' kind lets tags proxy people-categories (a burnout trigger).
    kind: Mapped[str | None] = mapped_column(String(16), default="general")

    user: Mapped["User"] = relationship(back_populates="tags")  # noqa: F821
    events: Mapped[list["Event"]] = relationship(  # noqa: F821
        secondary=event_tag, back_populates="tags"
    )

    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_tag_user_name"),)
