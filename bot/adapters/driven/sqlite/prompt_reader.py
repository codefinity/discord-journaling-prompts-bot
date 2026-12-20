"""Reads prompts with plain SQL (read side; driven adapter for the PromptReader port).

The queries read the tables the write side defines in
adapters/driven/sqlalchemy/models.py, and build read models straight from the
rows. The connection is opened with PRAGMA query_only, so SQLite itself refuses
any write that slips in here.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Self

import aiosqlite

from bot.core.domain.prompt import PromptStatus
from bot.core.ports.driven.prompt_reader import PromptReader
from bot.core.ports.driving.queries.curation import PromptSummary
from bot.core.ports.driving.queries.journaling import PromptCard

_LIKES = "(SELECT COUNT(*) FROM prompt_reactions AS r WHERE r.prompt_id = p.id AND r.reaction = 'like')"
_DISLIKES = "(SELECT COUNT(*) FROM prompt_reactions AS r WHERE r.prompt_id = p.id AND r.reaction = 'dislike')"

# Only approved prompts have a card: members never see the others.
_CARD_SQL = f"""
SELECT p.id, p.guild_id, p.text, p.submitted_by, {_LIKES} AS likes, {_DISLIKES} AS dislikes
FROM prompts AS p
WHERE p.id = :prompt_id AND p.status = 'approved'
"""

# Column order matches PromptSummary's fields; _to_summary relies on it.
_SUMMARY_SQL = f"""
SELECT
    p.id, p.guild_id, p.channel_id, p.text, p.status,
    p.submitted_by, p.submitted_at, p.reviewed_by, p.reviewed_at,
    (SELECT COUNT(*) FROM prompt_showings AS s WHERE s.prompt_id = p.id) AS times_shown,
    {_LIKES} AS likes,
    {_DISLIKES} AS dislikes
FROM prompts AS p
"""

_GUILD_SQL = _SUMMARY_SQL + "WHERE p.guild_id = :guild_id AND (:status IS NULL OR p.status = :status)\nORDER BY p.id"
_SUBMITTER_SQL = _SUMMARY_SQL + "WHERE p.submitted_by = :user_id\nORDER BY p.id"
_ONE_SQL = _SUMMARY_SQL + "WHERE p.id = :prompt_id"


class SqlitePromptReader(PromptReader):
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        """Open the database file for reading. The write side must have created its tables first."""
        connection = await aiosqlite.connect(path)
        try:
            await connection.execute("PRAGMA query_only = ON")
        except BaseException:
            await connection.close()
            raise
        return cls(connection)

    async def close(self) -> None:
        await self._db.close()

    async def get_card(self, prompt_id: int) -> PromptCard | None:
        async with self._db.execute(_CARD_SQL, {"prompt_id": prompt_id}) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        prompt_id, guild_id, text, submitted_by, likes, dislikes = row
        return PromptCard(
            prompt_id=prompt_id,
            guild_id=guild_id,
            text=text,
            submitted_by=submitted_by,
            likes=likes,
            dislikes=dislikes,
        )

    async def get_summary(self, prompt_id: int) -> PromptSummary | None:
        async with self._db.execute(_ONE_SQL, {"prompt_id": prompt_id}) as cursor:
            row = await cursor.fetchone()
        return _to_summary(row) if row is not None else None

    async def list_for_guild(self, guild_id: int, status: PromptStatus | None = None) -> list[PromptSummary]:
        parameters = {"guild_id": guild_id, "status": status.value if status is not None else None}
        async with self._db.execute(_GUILD_SQL, parameters) as cursor:
            rows = await cursor.fetchall()
        return [_to_summary(row) for row in rows]

    async def list_submitted_by(self, user_id: int) -> list[PromptSummary]:
        async with self._db.execute(_SUBMITTER_SQL, {"user_id": user_id}) as cursor:
            rows = await cursor.fetchall()
        return [_to_summary(row) for row in rows]


def _to_summary(row: aiosqlite.Row | tuple) -> PromptSummary:
    (
        prompt_id,
        guild_id,
        channel_id,
        text,
        status,
        submitted_by,
        submitted_at,
        reviewed_by,
        reviewed_at,
        times_shown,
        likes,
        dislikes,
    ) = row
    return PromptSummary(
        prompt_id=prompt_id,
        guild_id=guild_id,
        channel_id=channel_id,
        text=text,
        status=PromptStatus(status),
        submitted_by=submitted_by,
        submitted_at=_utc(submitted_at),
        reviewed_by=reviewed_by,
        reviewed_at=_utc(reviewed_at) if reviewed_at is not None else None,
        times_shown=times_shown,
        likes=likes,
        dislikes=dislikes,
    )


def _utc(text: str) -> datetime:
    """SQLite keeps CURRENT_TIMESTAMP as text in UTC, such as '2026-12-20 09:30:00'."""
    return datetime.fromisoformat(text).replace(tzinfo=UTC)
