"""Features 7 and 8 and the API: submitting prompts, and their review by admins (use cases over fakes)."""

import asyncio
from dataclasses import replace

import pytest

from bot.core.domain.errors import (
    CannotViewChannel,
    InvalidPromptText,
    NotAJournalingChannel,
    NotAnAdmin,
    PromptNotFound,
    PromptNotPending,
)
from bot.core.domain.prompt import TEXT_MAX_LENGTH, PromptStatus, Verdict
from bot.core.ports.driven.chat_platform import ChannelInfo, ChannelKind
from bot.core.ports.driving.commands.curation import ReviewPromptRequest, SubmitPromptRequest
from bot.core.ports.driving.queries.curation import (
    GetReviewCardRequest,
    ListGuildPromptsRequest,
    ListMyPromptsRequest,
)
from bot.core.use_cases.commands.review_prompt import ReviewPrompt
from bot.core.use_cases.commands.submit_prompt import SubmitPrompt
from bot.core.use_cases.queries.get_review_card import GetReviewCard
from bot.core.use_cases.queries.list_guild_prompts import ListGuildPrompts
from bot.core.use_cases.queries.list_my_prompts import ListMyPrompts
from tests.fakes import (
    ADMIN_CHANNEL_ID,
    ADMIN_CHANNEL_IDS,
    ADMIN_ID,
    CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    JOURNALING_CHANNEL_IDS,
    MANAGER_ID,
    MEMBER_ID,
    OTHER_ADMIN_ID,
    OTHER_GUILD_ID,
    OTHER_MEMBER_ID,
    PLAIN_VOICE_CHANNEL_ID,
    STRANGER_ID,
    add_prompt,
)


def submit(platform, store, *, actor_id=MEMBER_ID, channel_id=CHANNEL_ID, text="What are you proud of this week?"):
    use_case = SubmitPrompt(platform=platform, prompts=store, journaling_channel_ids=JOURNALING_CHANNEL_IDS)
    return asyncio.run(use_case.execute(SubmitPromptRequest(actor_id=actor_id, channel_id=channel_id, text=text)))


def review(platform, store, prompt_id, verdict=Verdict.APPROVE, *, actor_id=MANAGER_ID, admin_channel_ids=ADMIN_CHANNEL_IDS):
    use_case = ReviewPrompt(platform=platform, prompts=store, admin_channel_ids=admin_channel_ids)
    return asyncio.run(use_case.execute(ReviewPromptRequest(actor_id=actor_id, prompt_id=prompt_id, verdict=verdict)))


def review_card(platform, store, prompt_id, *, actor_id=MEMBER_ID, admin_channel_ids=ADMIN_CHANNEL_IDS):
    use_case = GetReviewCard(platform=platform, reader=store, admin_channel_ids=admin_channel_ids)
    return asyncio.run(use_case.execute(GetReviewCardRequest(actor_id=actor_id, prompt_id=prompt_id)))


def guild_prompts(platform, store, *, actor_id=MANAGER_ID, guild_id=GUILD_ID, status=None):
    use_case = ListGuildPrompts(platform=platform, reader=store, admin_channel_ids=ADMIN_CHANNEL_IDS)
    return asyncio.run(use_case.execute(ListGuildPromptsRequest(actor_id=actor_id, guild_id=guild_id, status=status)))


# --- Submitting -----------------------------------------------------------------


def test_a_member_submits_a_pending_prompt_for_the_channels_server(platform, store):
    prompt_id = submit(platform, store, text="  What are you proud of\nthis week?  ")

    prompt = store.prompts[prompt_id]
    assert (prompt.guild_id, prompt.channel_id, prompt.submitted_by) == (GUILD_ID, CHANNEL_ID, MEMBER_ID)
    assert (prompt.text, prompt.status, prompt.reviewed_by) == (
        "What are you proud of\nthis week?",
        PromptStatus.PENDING,
        None,
    )


def test_a_prompt_from_another_server_belongs_to_that_server(platform, store):
    prompt_id = submit(platform, store, channel_id=ELSEWHERE_CHANNEL_ID)

    assert store.prompts[prompt_id].guild_id == OTHER_GUILD_ID


@pytest.mark.parametrize(
    ("actor_id", "channel_id", "error"),
    [
        (MEMBER_ID, PLAIN_VOICE_CHANNEL_ID, NotAJournalingChannel),
        (MEMBER_ID, HIDDEN_CHANNEL_ID, CannotViewChannel),
        (STRANGER_ID, CHANNEL_ID, CannotViewChannel),
    ],
)
def test_only_members_who_can_see_a_journaling_channel_submit(platform, store, actor_id, channel_id, error):
    with pytest.raises(error):
        submit(platform, store, actor_id=actor_id, channel_id=channel_id)
    assert store.prompts == {}


@pytest.mark.parametrize("text", ["", "  \n ", "x" * (TEXT_MAX_LENGTH + 1)])
def test_a_blank_or_too_long_prompt_is_refused(platform, store, text):
    with pytest.raises(InvalidPromptText):
        submit(platform, store, text=text)
    assert store.prompts == {}


# --- Reviewing ------------------------------------------------------------------


@pytest.mark.parametrize(("verdict", "status"), [(Verdict.APPROVE, PromptStatus.APPROVED), (Verdict.REJECT, PromptStatus.REJECTED)])
@pytest.mark.parametrize("admin", [MANAGER_ID, ADMIN_ID], ids=["manage-server", "sees-admin-channel"])
def test_an_admin_reviews_a_prompt(platform, store, verdict, status, admin):
    prompt_id = submit(platform, store)

    review(platform, store, prompt_id, verdict, actor_id=admin)

    assert (store.prompts[prompt_id].status, store.prompts[prompt_id].reviewed_by) == (status, admin)


@pytest.mark.parametrize("actor_id", [MEMBER_ID, OTHER_MEMBER_ID, OTHER_ADMIN_ID, STRANGER_ID])
def test_only_an_admin_of_the_prompts_server_reviews_it(platform, store, actor_id):
    prompt_id = submit(platform, store)

    with pytest.raises(NotAnAdmin):
        review(platform, store, prompt_id, actor_id=actor_id)
    assert store.prompts[prompt_id].status is PromptStatus.PENDING


def test_an_admin_channel_everyone_can_see_makes_no_one_an_admin(platform, store):
    platform.channels[ADMIN_CHANNEL_ID] = replace(platform.channels[ADMIN_CHANNEL_ID], everyone_can_view=True)
    prompt_id = submit(platform, store)

    with pytest.raises(NotAnAdmin):
        review(platform, store, prompt_id, actor_id=ADMIN_ID)
    review(platform, store, prompt_id, actor_id=MANAGER_ID)  # Manage Server still counts.


def test_a_voice_channel_is_never_an_admin_channel(platform, store):
    platform.channels[ADMIN_CHANNEL_ID] = replace(platform.channels[ADMIN_CHANNEL_ID], kind=ChannelKind.VOICE)
    prompt_id = submit(platform, store)

    with pytest.raises(NotAnAdmin):
        review(platform, store, prompt_id, actor_id=ADMIN_ID)


def test_without_an_admin_channel_only_server_managers_review(platform, store):
    prompt_id = submit(platform, store)

    with pytest.raises(NotAnAdmin):
        review(platform, store, prompt_id, actor_id=ADMIN_ID, admin_channel_ids=frozenset())
    review(platform, store, prompt_id, actor_id=MANAGER_ID, admin_channel_ids=frozenset())


def test_a_server_uses_its_admin_channel_with_the_lowest_id(platform, store):
    platform.channels[39] = ChannelInfo(39, GUILD_ID, "old-review", ChannelKind.TEXT, everyone_can_view=False)
    platform.only_for[39] = {OTHER_MEMBER_ID}
    prompt_id = submit(platform, store)

    with pytest.raises(NotAnAdmin):
        review(platform, store, prompt_id, actor_id=ADMIN_ID, admin_channel_ids=ADMIN_CHANNEL_IDS | {39})
    review(platform, store, prompt_id, actor_id=OTHER_MEMBER_ID, admin_channel_ids=ADMIN_CHANNEL_IDS | {39})


def test_reviewing_an_unknown_prompt_is_refused(platform, store):
    with pytest.raises(PromptNotFound):
        review(platform, store, 404)


def test_a_review_is_final(platform, store):
    prompt_id = submit(platform, store)
    review(platform, store, prompt_id, Verdict.APPROVE)

    with pytest.raises(PromptNotPending) as refusal:
        review(platform, store, prompt_id, Verdict.REJECT, actor_id=ADMIN_ID)
    assert refusal.value.status is PromptStatus.APPROVED
    assert store.prompts[prompt_id].reviewed_by == MANAGER_ID


def test_of_two_admins_reviewing_at_once_the_first_wins(platform, store):
    prompt_id = submit(platform, store)

    def another_admin_rejects_first(prompt):
        store.before_save_review = lambda prompt: None
        store.prompts[prompt_id] = replace(store.prompts[prompt_id], status=PromptStatus.REJECTED, reviewed_by=ADMIN_ID)

    store.before_save_review = another_admin_rejects_first
    with pytest.raises(PromptNotPending) as refusal:
        review(platform, store, prompt_id, Verdict.APPROVE, actor_id=MANAGER_ID)

    assert refusal.value.status is PromptStatus.REJECTED
    assert store.prompts[prompt_id].reviewed_by == ADMIN_ID


# --- The review card ------------------------------------------------------------


def test_the_submitter_gets_the_review_card_and_where_it_goes(platform, store):
    prompt_id = submit(platform, store)

    card = review_card(platform, store, prompt_id, actor_id=MEMBER_ID)

    assert (card.prompt.prompt_id, card.prompt.status, card.admin_channel_id) == (
        prompt_id,
        PromptStatus.PENDING,
        ADMIN_CHANNEL_ID,
    )


@pytest.mark.parametrize("actor_id", [ADMIN_ID, MANAGER_ID])
def test_admins_get_the_review_card(platform, store, actor_id):
    prompt_id = submit(platform, store)

    assert review_card(platform, store, prompt_id, actor_id=actor_id).prompt.prompt_id == prompt_id


@pytest.mark.parametrize("actor_id", [OTHER_MEMBER_ID, OTHER_ADMIN_ID, STRANGER_ID])
def test_anyone_else_is_told_there_is_no_such_prompt(platform, store, actor_id):
    prompt_id = submit(platform, store)

    with pytest.raises(PromptNotFound):
        review_card(platform, store, prompt_id, actor_id=actor_id)


def test_a_server_without_an_admin_channel_has_nowhere_for_the_card(platform, store):
    prompt_id = submit(platform, store)

    assert review_card(platform, store, prompt_id, admin_channel_ids=frozenset()).admin_channel_id is None


# --- Listing --------------------------------------------------------------------


def test_an_admin_lists_the_servers_prompts_by_status(platform, store):
    pending = add_prompt(store, status=PromptStatus.PENDING)
    approved = add_prompt(store)
    add_prompt(store, status=PromptStatus.PENDING, guild_id=OTHER_GUILD_ID, channel_id=ELSEWHERE_CHANNEL_ID)

    assert [p.prompt_id for p in guild_prompts(platform, store)] == [pending, approved]
    assert [p.prompt_id for p in guild_prompts(platform, store, status=PromptStatus.PENDING, actor_id=ADMIN_ID)] == [pending]


@pytest.mark.parametrize(("actor_id", "guild_id"), [(MEMBER_ID, GUILD_ID), (OTHER_ADMIN_ID, GUILD_ID), (MANAGER_ID, 404)])
def test_only_an_admin_of_the_server_lists_its_prompts(platform, store, actor_id, guild_id):
    with pytest.raises(NotAnAdmin):
        guild_prompts(platform, store, actor_id=actor_id, guild_id=guild_id)


def test_a_member_lists_the_prompts_they_submitted_in_every_server(platform, store):
    mine = submit(platform, store)
    submit(platform, store, actor_id=OTHER_MEMBER_ID)
    mine_elsewhere = submit(platform, store, channel_id=ELSEWHERE_CHANNEL_ID)

    listed = asyncio.run(ListMyPrompts(reader=store).execute(ListMyPromptsRequest(actor_id=MEMBER_ID)))

    assert [p.prompt_id for p in listed] == [mine, mine_elsewhere]
