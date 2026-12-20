"""The read side (plain SQL) against tables that the write side (SQLAlchemy) created and filled.

This also checks that the read side's SQL still matches the schema in
adapters/driven/sqlalchemy/models.py.
"""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.prompt_reactions import SqlAlchemyPromptReactions
from bot.adapters.driven.sqlalchemy.prompt_repository import SqlAlchemyPromptRepository
from bot.adapters.driven.sqlalchemy.prompt_showings import SqlAlchemyPromptShowings
from bot.adapters.driven.sqlite.prompt_reader import SqlitePromptReader
from bot.core.domain.prompt import NewPrompt, PromptStatus, Reaction, Verdict
from bot.core.ports.driving.queries.curation import PromptSummary
from bot.core.ports.driving.queries.journaling import PromptCard

GUILD_ID = 1234567890123456789
OTHER_GUILD_ID = 1234567890123456780
CHANNEL_ID = 1234567890123456790
OTHER_CHANNEL_ID = 1234567890123456791
SUBMITTER_ID = 1234567890123456792
MEMBER_ID = 1234567890123456793
OTHER_MEMBER_ID = 1234567890123456794
ADMIN_ID = 1234567890123456795


def run_with_reader(path, steps):
    """Fill the database through the write side, then run steps(write, reader)."""

    async def run():
        database = await Database.open(path)
        reader = await SqlitePromptReader.open(path)
        try:
            return await steps(Write(database), reader)
        finally:
            await reader.close()
            await database.close()

    return asyncio.run(run())


class Write:
    def __init__(self, database: Database) -> None:
        self.prompts = SqlAlchemyPromptRepository(database.sessions)
        self.showings = SqlAlchemyPromptShowings(database.sessions)
        self.reactions = SqlAlchemyPromptReactions(database.sessions)

    async def submit(self, *, guild_id=GUILD_ID, text="What did you learn today?\nHow?", submitted_by=SUBMITTER_ID) -> int:
        return await self.prompts.add(
            NewPrompt(guild_id=guild_id, channel_id=CHANNEL_ID, text=text, submitted_by=submitted_by)
        )

    async def review(self, prompt_id: int, verdict: Verdict) -> None:
        prompt = await self.prompts.get(prompt_id)
        await self.prompts.save_review(prompt.review(verdict, ADMIN_ID))

    async def show(self, prompt_id: int, channel_id: int = CHANNEL_ID) -> None:
        await self.showings.record(prompt_id=prompt_id, channel_id=channel_id, requested_by=MEMBER_ID)

    async def react(self, user_id: int, prompt_id: int, reaction: Reaction) -> None:
        await self.reactions.record_reaction(user_id=user_id, prompt_id=prompt_id, reaction=reaction)


def test_get_card_shows_an_approved_prompt_with_its_likes_and_dislikes(tmp_path):
    async def steps(write, reader):
        prompt_id = await write.submit()
        pending = await reader.get_card(prompt_id)
        await write.review(prompt_id, Verdict.APPROVE)
        fresh = await reader.get_card(prompt_id)
        await write.react(MEMBER_ID, prompt_id, Reaction.LIKE)
        await write.react(OTHER_MEMBER_ID, prompt_id, Reaction.DISLIKE)
        await write.react(ADMIN_ID, prompt_id, Reaction.LIKE)
        reacted = await reader.get_card(prompt_id)
        return prompt_id, pending, fresh, reacted, await reader.get_card(404)

    prompt_id, pending, fresh, reacted, unknown = run_with_reader(tmp_path / "bot.db", steps)

    assert pending is None
    assert fresh == PromptCard(
        prompt_id=prompt_id,
        guild_id=GUILD_ID,
        text="What did you learn today?\nHow?",
        submitted_by=SUBMITTER_ID,
        likes=0,
        dislikes=0,
    )
    assert (reacted.likes, reacted.dislikes) == (2, 1)
    assert unknown is None


def test_a_rejected_prompt_has_no_card(tmp_path):
    async def steps(write, reader):
        prompt_id = await write.submit()
        await write.review(prompt_id, Verdict.REJECT)
        return await reader.get_card(prompt_id)

    assert run_with_reader(tmp_path / "bot.db", steps) is None


def test_list_for_guild_counts_showings_likes_and_dislikes(tmp_path):
    async def steps(write, reader):
        popular = await write.submit(text="Popular")
        pending = await write.submit(text="Pending")
        await write.submit(guild_id=OTHER_GUILD_ID, text="Elsewhere")
        await write.review(popular, Verdict.APPROVE)
        await write.show(popular, CHANNEL_ID)
        await write.show(popular, OTHER_CHANNEL_ID)
        await write.show(popular, CHANNEL_ID)
        await write.react(MEMBER_ID, popular, Reaction.LIKE)
        await write.react(OTHER_MEMBER_ID, popular, Reaction.DISLIKE)
        return popular, pending, await reader.list_for_guild(GUILD_ID)

    popular, pending, prompts = run_with_reader(tmp_path / "bot.db", steps)

    assert [p.prompt_id for p in prompts] == [popular, pending]
    first, second = prompts
    assert (first.status, first.times_shown, first.likes, first.dislikes) == (PromptStatus.APPROVED, 3, 1, 1)
    assert (second.status, second.times_shown, second.likes, second.dislikes) == (PromptStatus.PENDING, 0, 0, 0)
    assert (first.reviewed_by, second.reviewed_by, second.reviewed_at) == (ADMIN_ID, None, None)
    assert first.channel_id == CHANNEL_ID


def test_list_for_guild_filters_by_status(tmp_path):
    async def steps(write, reader):
        approved, rejected, pending = await write.submit(), await write.submit(), await write.submit()
        await write.review(approved, Verdict.APPROVE)
        await write.review(rejected, Verdict.REJECT)
        by_status = {
            status: [p.prompt_id for p in await reader.list_for_guild(GUILD_ID, status)] for status in PromptStatus
        }
        return (approved, rejected, pending), by_status

    (approved, rejected, pending), by_status = run_with_reader(tmp_path / "bot.db", steps)

    assert by_status == {
        PromptStatus.APPROVED: [approved],
        PromptStatus.REJECTED: [rejected],
        PromptStatus.PENDING: [pending],
    }


def test_list_submitted_by_returns_the_submitters_prompts_in_every_server(tmp_path):
    async def steps(write, reader):
        mine = await write.submit()
        await write.submit(submitted_by=MEMBER_ID)
        mine_elsewhere = await write.submit(guild_id=OTHER_GUILD_ID)
        return [mine, mine_elsewhere], await reader.list_submitted_by(SUBMITTER_ID)

    expected, prompts = run_with_reader(tmp_path / "bot.db", steps)

    assert [p.prompt_id for p in prompts] == expected
    assert {p.submitted_by for p in prompts} == {SUBMITTER_ID}


def test_get_summary_returns_one_prompt_as_listed(tmp_path):
    async def steps(write, reader):
        await write.submit(text="Before")
        prompt_id = await write.submit(text="This one")
        await write.review(prompt_id, Verdict.REJECT)
        await write.react(MEMBER_ID, prompt_id, Reaction.DISLIKE)
        [listed] = [p for p in await reader.list_for_guild(GUILD_ID) if p.prompt_id == prompt_id]
        return listed, await reader.get_summary(prompt_id), await reader.get_summary(404)

    listed, prompt, missing = run_with_reader(tmp_path / "bot.db", steps)

    assert prompt == listed
    assert (prompt.text, prompt.status, prompt.reviewed_by, prompt.dislikes) == (
        "This one",
        PromptStatus.REJECTED,
        ADMIN_ID,
        1,
    )
    assert missing is None


def test_times_are_read_as_utc(tmp_path):
    async def steps(write, reader):
        prompt_id = await write.submit()
        await write.review(prompt_id, Verdict.APPROVE)
        [prompt] = await reader.list_for_guild(GUILD_ID)
        return prompt

    before = datetime.now(UTC).replace(microsecond=0)
    prompt: PromptSummary = run_with_reader(tmp_path / "bot.db", steps)
    after = datetime.now(UTC) + timedelta(seconds=1)

    assert prompt.submitted_at.tzinfo is UTC
    assert before <= prompt.submitted_at <= prompt.reviewed_at <= after


def test_the_read_side_cannot_write(tmp_path):
    async def steps(write, reader):
        await write.submit()
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            await reader._db.execute("DELETE FROM prompts")
        return await reader.list_for_guild(GUILD_ID)

    assert len(run_with_reader(tmp_path / "bot.db", steps)) == 1
