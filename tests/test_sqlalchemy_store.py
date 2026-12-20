"""The write side (SQLAlchemy) against a real SQLite file."""

import asyncio
import sqlite3

import pytest
from sqlalchemy.exc import IntegrityError

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.prompt_reactions import SqlAlchemyPromptReactions
from bot.adapters.driven.sqlalchemy.prompt_repository import SqlAlchemyPromptRepository
from bot.adapters.driven.sqlalchemy.prompt_showings import SqlAlchemyPromptShowings
from bot.core.domain.prompt import NewPrompt, Prompt, PromptStatus, PromptUsage, Reaction, Verdict

GUILD_ID = 1234567890123456789  # realistic 19-digit Discord IDs
OTHER_GUILD_ID = 1234567890123456780
CHANNEL_ID = 1234567890123456790
OTHER_CHANNEL_ID = 1234567890123456791
MEMBER_ID = 1234567890123456792
OTHER_MEMBER_ID = 1234567890123456793
ADMIN_ID = 1234567890123456794


def new_prompt(guild_id=GUILD_ID, text="What are you grateful for today?"):
    return NewPrompt(guild_id=guild_id, channel_id=CHANNEL_ID, text=text, submitted_by=MEMBER_ID)


def rows(path, sql):
    with sqlite3.connect(path) as db:
        return db.execute(sql).fetchall()


class Store:
    """The write side's three repositories over one database, as main.py wires them."""

    def __init__(self, database: Database) -> None:
        self.prompts = SqlAlchemyPromptRepository(database.sessions)
        self.showings = SqlAlchemyPromptShowings(database.sessions)
        self.reactions = SqlAlchemyPromptReactions(database.sessions)

    async def approve(self, prompt_id: int) -> None:
        prompt = await self.prompts.get(prompt_id)
        assert prompt is not None
        assert await self.prompts.save_review(prompt.review(Verdict.APPROVE, ADMIN_ID))


def scenario(path, steps):
    """Run steps(store) against the database file, and return what it returns."""

    async def run():
        database = await Database.open(path)
        try:
            return await steps(Store(database))
        finally:
            await database.close()

    return asyncio.run(run())


def test_add_saves_a_pending_prompt_with_a_submission_time(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        first = await store.prompts.add(new_prompt())
        second = await store.prompts.add(new_prompt())
        return first, second, await store.prompts.get(first)

    first, second, saved = scenario(path, steps)

    assert second > first
    assert saved == Prompt(
        prompt_id=first,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        text="What are you grateful for today?",
        submitted_by=MEMBER_ID,
        status=PromptStatus.PENDING,
        reviewed_by=None,
    )
    [(status, submitted_at, reviewed_at)] = rows(
        path, f"SELECT status, submitted_at, reviewed_at FROM prompts WHERE id = {first}"
    )
    assert (status, reviewed_at) == ("pending", None)
    assert submitted_at is not None


def test_get_returns_none_for_an_unknown_prompt(tmp_path):
    async def steps(store):
        return await store.prompts.get(404)

    assert scenario(tmp_path / "bot.db", steps) is None


def test_save_review_records_the_reviewer_and_time_once(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        prompt_id = await store.prompts.add(new_prompt())
        pending = await store.prompts.get(prompt_id)
        first = await store.prompts.save_review(pending.review(Verdict.APPROVE, ADMIN_ID))
        second = await store.prompts.save_review(pending.review(Verdict.REJECT, OTHER_MEMBER_ID))
        return prompt_id, first, second, await store.prompts.get(prompt_id)

    prompt_id, first, second, saved = scenario(path, steps)

    assert (first, second) == (True, False)
    assert (saved.status, saved.reviewed_by) == (PromptStatus.APPROVED, ADMIN_ID)
    [(reviewed_at,)] = rows(path, f"SELECT reviewed_at FROM prompts WHERE id = {prompt_id}")
    assert reviewed_at is not None


def test_usage_in_counts_showings_in_the_channel_for_the_servers_approved_prompts(tmp_path):
    async def steps(store):
        await store.prompts.add(new_prompt())  # pending: never counted
        first = await store.prompts.add(new_prompt())
        elsewhere = await store.prompts.add(new_prompt(guild_id=OTHER_GUILD_ID))
        second = await store.prompts.add(new_prompt())
        for prompt_id in (first, elsewhere, second):
            await store.approve(prompt_id)
        before = await store.prompts.usage_in(guild_id=GUILD_ID, channel_id=CHANNEL_ID)
        for _ in range(2):
            await store.showings.record(prompt_id=first, channel_id=CHANNEL_ID, requested_by=MEMBER_ID)
        await store.showings.record(prompt_id=second, channel_id=OTHER_CHANNEL_ID, requested_by=MEMBER_ID)
        after = await store.prompts.usage_in(guild_id=GUILD_ID, channel_id=CHANNEL_ID)
        other_channel = await store.prompts.usage_in(guild_id=GUILD_ID, channel_id=OTHER_CHANNEL_ID)
        return (first, second), before, after, other_channel

    (first, second), before, after, other_channel = scenario(tmp_path / "bot.db", steps)

    assert before == [PromptUsage(first, 0), PromptUsage(second, 0)]
    assert after == [PromptUsage(first, 2), PromptUsage(second, 0)]
    assert other_channel == [PromptUsage(first, 0), PromptUsage(second, 1)]


def test_showings_are_recorded_by_channel(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        prompt_id = await store.prompts.add(new_prompt())
        before = await store.showings.was_shown_in(prompt_id=prompt_id, channel_id=CHANNEL_ID)
        await store.showings.record(prompt_id=prompt_id, channel_id=CHANNEL_ID, requested_by=MEMBER_ID)
        here = await store.showings.was_shown_in(prompt_id=prompt_id, channel_id=CHANNEL_ID)
        elsewhere = await store.showings.was_shown_in(prompt_id=prompt_id, channel_id=OTHER_CHANNEL_ID)
        return before, here, elsewhere

    assert scenario(path, steps) == (False, True, False)
    [(channel_id, requested_by, shown_at)] = rows(path, "SELECT channel_id, requested_by, shown_at FROM prompt_showings")
    assert (channel_id, requested_by) == (CHANNEL_ID, MEMBER_ID)
    assert shown_at is not None


def test_the_database_refuses_a_showing_of_a_prompt_that_does_not_exist(tmp_path):
    async def steps(store):
        with pytest.raises(IntegrityError):
            await store.showings.record(prompt_id=404, channel_id=CHANNEL_ID, requested_by=MEMBER_ID)

    scenario(tmp_path / "bot.db", steps)


def test_record_reaction_keeps_one_reaction_per_member_and_prompt(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        prompt_id = await store.prompts.add(new_prompt())
        await store.reactions.record_reaction(user_id=MEMBER_ID, prompt_id=prompt_id, reaction=Reaction.LIKE)
        await store.reactions.record_reaction(user_id=MEMBER_ID, prompt_id=prompt_id, reaction=Reaction.DISLIKE)
        await store.reactions.record_reaction(user_id=OTHER_MEMBER_ID, prompt_id=prompt_id, reaction=Reaction.LIKE)

    scenario(path, steps)

    assert rows(path, "SELECT user_id, reaction FROM prompt_reactions ORDER BY user_id") == [
        (MEMBER_ID, "dislike"),
        (OTHER_MEMBER_ID, "like"),
    ]
    assert all(reacted_at is not None for (reacted_at,) in rows(path, "SELECT reacted_at FROM prompt_reactions"))


def test_two_clicks_at_once_leave_one_reaction(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        prompt_id = await store.prompts.add(new_prompt())
        await asyncio.gather(
            *(
                store.reactions.record_reaction(user_id=MEMBER_ID, prompt_id=prompt_id, reaction=reaction)
                for reaction in (Reaction.LIKE, Reaction.DISLIKE, Reaction.LIKE)
            )
        )

    scenario(path, steps)

    assert rows(path, "SELECT COUNT(*) FROM prompt_reactions") == [(1,)]


def test_the_database_refuses_a_reaction_to_a_prompt_that_does_not_exist(tmp_path):
    async def steps(store):
        with pytest.raises(IntegrityError):
            await store.reactions.record_reaction(user_id=MEMBER_ID, prompt_id=404, reaction=Reaction.LIKE)

    scenario(tmp_path / "bot.db", steps)


def test_the_database_refuses_a_review_without_a_reviewer(tmp_path):
    path = tmp_path / "bot.db"
    scenario(path, lambda store: store.prompts.add(new_prompt()))

    with pytest.raises(sqlite3.IntegrityError), sqlite3.connect(path) as db:
        db.execute("UPDATE prompts SET status = 'approved'")


def test_the_database_refuses_an_empty_prompt(tmp_path):
    path = tmp_path / "bot.db"
    scenario(path, lambda store: store.prompts.add(new_prompt()))

    with pytest.raises(sqlite3.IntegrityError), sqlite3.connect(path) as db:
        db.execute("UPDATE prompts SET text = ''")


def test_opening_an_existing_database_keeps_its_rows(tmp_path):
    path = tmp_path / "bot.db"
    scenario(path, lambda store: store.prompts.add(new_prompt()))
    scenario(path, lambda store: store.prompts.add(new_prompt()))

    assert rows(path, "SELECT COUNT(*) FROM prompts") == [(2,)]
