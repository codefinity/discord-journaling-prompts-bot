"""The database schema, as SQLAlchemy ORM models (write side).

The write side owns the schema: Database.open creates any missing table from
these models each time the bot starts. The read side (adapters/driven/sqlite/)
reads the same tables with plain SQL, so a change here must be made there too;
tests/test_sqlite_prompt_reader.py runs that SQL against these tables.

Discord IDs (snowflakes) are BIGINT: they fit in a signed 64-bit integer,
which is what both SQLite and Postgres use for BIGINT. Times are UTC, set by
the database with CURRENT_TIMESTAMP so they all have the same format.
"""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from bot.core.domain.prompt import TEXT_MAX_LENGTH, PromptStatus, Reaction


def _one_of(column: str, values: type[PromptStatus] | type[Reaction]) -> str:
    return f"{column} IN ({', '.join(repr(value.value) for value in values)})"


class Base(DeclarativeBase):
    pass


class PromptRow(Base):
    """One row for each prompt submitted, from /addjournalingprompt or the API, whatever its review."""

    __tablename__ = "prompts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)  # the server whose members are shown it
    channel_id: Mapped[int] = mapped_column(BigInteger)  # the journaling channel it was submitted from
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))  # a PromptStatus value
    submitted_by: Mapped[int] = mapped_column(BigInteger)  # Discord user ID
    submitted_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger)  # Discord user ID of the admin
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint(_one_of("status", PromptStatus), name="ck_prompts_status"),
        CheckConstraint(f"length(text) BETWEEN 1 AND {TEXT_MAX_LENGTH}", name="ck_prompts_text"),
        # A prompt has a reviewer and a review time exactly when it is no longer pending.
        CheckConstraint(
            "(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL)"
            " OR (status <> 'pending' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_prompts_review",
        ),
        # Picking a server's approved prompts, and listing a server's prompts by status.
        Index("ix_prompts_guild_id_status", "guild_id", "status"),
        # Listing a submitter's prompts.
        Index("ix_prompts_submitted_by", "submitted_by"),
    )


class PromptShowingRow(Base):
    """One row each time a prompt is posted in a journaling channel, so a channel sees every prompt before repeats."""

    __tablename__ = "prompt_showings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prompt_id: Mapped[int] = mapped_column(ForeignKey("prompts.id"))
    channel_id: Mapped[int] = mapped_column(BigInteger)  # the journaling channel it was posted in
    requested_by: Mapped[int] = mapped_column(BigInteger)  # Discord user ID of who used /journalingprompt
    shown_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    __table_args__ = (
        # Counting how often each prompt was shown in a channel, and whether it was.
        Index("ix_prompt_showings_channel_id_prompt_id", "channel_id", "prompt_id"),
        # Counting how often a prompt was shown in all.
        Index("ix_prompt_showings_prompt_id", "prompt_id"),
    )


class PromptReactionRow(Base):
    """A member's like or dislike of a prompt. A new reaction replaces the old one."""

    __tablename__ = "prompt_reactions"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    prompt_id: Mapped[int] = mapped_column(ForeignKey("prompts.id"), primary_key=True)
    reaction: Mapped[str] = mapped_column(String(16))  # a Reaction value
    reacted_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    __table_args__ = (
        CheckConstraint(_one_of("reaction", Reaction), name="ck_prompt_reactions_reaction"),
        # Counting a prompt's likes and dislikes. The primary key covers one member's reactions.
        Index("ix_prompt_reactions_prompt_id", "prompt_id"),
    )
