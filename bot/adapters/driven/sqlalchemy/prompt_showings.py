"""Records each time a prompt is posted in a journaling channel, with the SQLAlchemy ORM (write side; PromptShowings port)."""

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import PromptShowingRow
from bot.core.ports.driven.prompt_showings import PromptShowings


class SqlAlchemyPromptShowings(PromptShowings):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record(self, *, prompt_id: int, channel_id: int, requested_by: int) -> None:
        async with self._sessions.begin() as session:
            # shown_at is filled in by the database default.
            session.add(PromptShowingRow(prompt_id=prompt_id, channel_id=channel_id, requested_by=requested_by))

    async def was_shown_in(self, *, prompt_id: int, channel_id: int) -> bool:
        statement = select(
            exists().where(PromptShowingRow.prompt_id == prompt_id, PromptShowingRow.channel_id == channel_id)
        )
        async with self._sessions() as session:
            return bool(await session.scalar(statement))
