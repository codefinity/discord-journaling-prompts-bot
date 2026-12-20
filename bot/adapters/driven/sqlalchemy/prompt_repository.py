"""Stores prompts with the SQLAlchemy ORM (write side; driven adapter for the PromptRepository port)."""

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import PromptRow, PromptShowingRow
from bot.core.domain.prompt import NewPrompt, Prompt, PromptStatus, PromptUsage
from bot.core.ports.driven.prompt_repository import PromptRepository


class SqlAlchemyPromptRepository(PromptRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, prompt: NewPrompt) -> int:
        row = PromptRow(
            guild_id=prompt.guild_id,
            channel_id=prompt.channel_id,
            text=prompt.text,
            status=PromptStatus.PENDING.value,
            submitted_by=prompt.submitted_by,
        )  # submitted_at is filled in by the database default.
        async with self._sessions.begin() as session:
            session.add(row)
            await session.flush()  # assigns the ID
            return row.id

    async def get(self, prompt_id: int) -> Prompt | None:
        async with self._sessions() as session:
            row = await session.get(PromptRow, prompt_id)
            return _to_prompt(row) if row is not None else None

    async def save_review(self, prompt: Prompt) -> bool:
        # The WHERE on status makes the check and the change one step, so two
        # admins reviewing at once cannot both succeed.
        statement = (
            update(PromptRow)
            .where(PromptRow.id == prompt.prompt_id, PromptRow.status == PromptStatus.PENDING.value)
            .values(
                status=prompt.status.value,
                reviewed_by=prompt.reviewed_by,
                reviewed_at=func.current_timestamp(),
            )
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            result = await session.execute(statement)
            return result.rowcount == 1

    async def usage_in(self, *, guild_id: int, channel_id: int) -> list[PromptUsage]:
        times_shown = (
            select(PromptShowingRow.prompt_id, func.count().label("times"))
            .where(PromptShowingRow.channel_id == channel_id)
            .group_by(PromptShowingRow.prompt_id)
            .subquery()
        )
        statement = (
            select(PromptRow.id, func.coalesce(times_shown.c.times, 0))
            .outerjoin(times_shown, times_shown.c.prompt_id == PromptRow.id)
            .where(PromptRow.guild_id == guild_id, PromptRow.status == PromptStatus.APPROVED.value)
            .order_by(PromptRow.id)
        )
        async with self._sessions() as session:
            result = await session.execute(statement)
            return [PromptUsage(prompt_id=prompt_id, times_shown=times) for prompt_id, times in result.all()]


def _to_prompt(row: PromptRow) -> Prompt:
    return Prompt(
        prompt_id=row.id,
        guild_id=row.guild_id,
        channel_id=row.channel_id,
        text=row.text,
        submitted_by=row.submitted_by,
        status=PromptStatus(row.status),
        reviewed_by=row.reviewed_by,
    )
