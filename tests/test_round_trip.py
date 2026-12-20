"""Every feature end to end, through main.build_use_cases, on the real database adapters.

Commands go through the write side (SQLAlchemy) and queries through the read
side (plain SQL), on one SQLite file, as when the bot runs. Only Discord is faked.
"""

import asyncio

import pytest

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.prompt_reactions import SqlAlchemyPromptReactions
from bot.adapters.driven.sqlalchemy.prompt_repository import SqlAlchemyPromptRepository
from bot.adapters.driven.sqlalchemy.prompt_showings import SqlAlchemyPromptShowings
from bot.adapters.driven.sqlite.prompt_reader import SqlitePromptReader
from bot.core.domain.errors import PromptNotShown
from bot.core.domain.prompt import PromptStatus, Reaction, Verdict
from bot.core.ports.driving.commands.curation import ReviewPromptRequest, SubmitPromptRequest
from bot.core.ports.driving.commands.journaling import ReactToPromptRequest, ShowPromptRequest
from bot.core.ports.driving.queries.curation import ListGuildPromptsRequest, ListMyPromptsRequest
from bot.core.ports.driving.queries.journaling import GetPromptCardRequest
from main import build_use_cases
from tests.fakes import (
    ADMIN_CHANNEL_IDS,
    ADMIN_ID,
    CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    GUILD_ID,
    JOURNALING_CHANNEL_IDS,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    FakeChatPlatform,
)


def test_submit_approve_show_and_react(tmp_path):
    async def run():
        path = tmp_path / "bot.db"
        database = await Database.open(path)
        reader = await SqlitePromptReader.open(path)
        try:
            bot, api = build_use_cases(
                platform=FakeChatPlatform(),
                prompts=SqlAlchemyPromptRepository(database.sessions),
                showings=SqlAlchemyPromptShowings(database.sessions),
                reactions=SqlAlchemyPromptReactions(database.sessions),
                reader=reader,
                journaling_channel_ids=JOURNALING_CHANNEL_IDS,
                admin_channel_ids=ADMIN_CHANNEL_IDS,
                choose=min,
            )

            # The API: a member of both servers submits two prompts in one and one in the other.
            async def submit(channel_id, text):
                request = SubmitPromptRequest(actor_id=MEMBER_ID, channel_id=channel_id, text=text)
                return await api.submit_prompt.execute(request)

            first = await submit(CHANNEL_ID, "First")
            rejected = await submit(OTHER_CHANNEL_ID, "Rejected")
            await submit(ELSEWHERE_CHANNEL_ID, "Elsewhere")
            pending = await api.list_guild_prompts.execute(
                ListGuildPromptsRequest(actor_id=ADMIN_ID, guild_id=GUILD_ID, status=PromptStatus.PENDING)
            )
            assert [p.prompt_id for p in pending] == [first, rejected]

            # An admin of GUILD approves one and rejects one. The other server's waits.
            for prompt_id, verdict in [(first, Verdict.APPROVE), (rejected, Verdict.REJECT)]:
                await bot.review_prompt.execute(ReviewPromptRequest(actor_id=ADMIN_ID, prompt_id=prompt_id, verdict=verdict))

            # Discord: a member uses /journalingprompt in a channel of GUILD: only its approved prompt.
            show = ShowPromptRequest(user_id=OTHER_MEMBER_ID, channel_id=OTHER_CHANNEL_ID)
            assert await bot.show_prompt.execute(show) == first
            assert await bot.show_prompt.execute(show) == first  # the only one, again

            # Members of the channel react from the card, and one changes their mind.
            for user_id, reaction in [(MEMBER_ID, Reaction.LIKE), (OTHER_MEMBER_ID, Reaction.LIKE), (MEMBER_ID, Reaction.DISLIKE)]:
                await bot.react_to_prompt.execute(
                    ReactToPromptRequest(user_id=user_id, channel_id=OTHER_CHANNEL_ID, prompt_id=first, reaction=reaction)
                )
            card = await bot.get_prompt_card.execute(GetPromptCardRequest(prompt_id=first))
            assert (card.text, card.likes, card.dislikes) == ("First", 1, 1)
            with pytest.raises(PromptNotShown):  # never posted in CHANNEL
                await bot.react_to_prompt.execute(
                    ReactToPromptRequest(user_id=MEMBER_ID, channel_id=CHANNEL_ID, prompt_id=first, reaction=Reaction.LIKE)
                )

            # The submitter follows their prompts: reviews, showings and reactions.
            mine = await api.list_my_prompts.execute(ListMyPromptsRequest(actor_id=MEMBER_ID))
            return [(p.prompt_id, p.status, p.reviewed_by, p.times_shown, p.likes, p.dislikes) for p in mine]
        finally:
            await reader.close()
            await database.close()

    first, rejected, elsewhere = 1, 2, 3
    assert asyncio.run(run()) == [
        (first, PromptStatus.APPROVED, ADMIN_ID, 2, 1, 1),
        (rejected, PromptStatus.REJECTED, ADMIN_ID, 0, 0, 0),
        (elsewhere, PromptStatus.PENDING, None, 0, 0, 0),
    ]
