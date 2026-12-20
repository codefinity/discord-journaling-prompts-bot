"""Features 1 to 6: /journalingprompt picks a prompt, and members like or dislike it (use cases over fakes)."""

import asyncio
import random

import pytest

from bot.core.domain.errors import CannotViewChannel, NotAJournalingChannel, PromptNotFound, PromptNotShown
from bot.core.domain.prompt import PromptStatus, Reaction
from bot.core.ports.driving.commands.journaling import ReactToPromptRequest, ShowPromptRequest
from bot.core.ports.driving.queries.journaling import (
    GetPromptCardRequest,
    JournalingChannel,
    ListJournalingChannelsRequest,
    PromptCard,
)
from bot.core.use_cases.commands.react_to_prompt import ReactToPrompt
from bot.core.use_cases.commands.show_prompt import ShowPrompt
from bot.core.use_cases.queries.get_prompt_card import GetPromptCard
from bot.core.use_cases.queries.list_journaling_channels import ListJournalingChannels
from tests.fakes import (
    CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    GONE_CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    JOURNALING_CHANNEL_IDS,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_GUILD_ID,
    OTHER_MEMBER_ID,
    PLAIN_VOICE_CHANNEL_ID,
    STRANGER_ID,
    TEXT_CHANNEL_ID,
    add_prompt,
)


def show(platform, store, *, user_id=MEMBER_ID, channel_id=CHANNEL_ID, choose=min):
    """Use /journalingprompt. By default the lowest ID is chosen among the candidates, so tests can tell which."""
    use_case = ShowPrompt(
        platform=platform,
        prompts=store,
        showings=store,
        journaling_channel_ids=JOURNALING_CHANNEL_IDS,
        choose=choose,
    )
    return asyncio.run(use_case.execute(ShowPromptRequest(user_id=user_id, channel_id=channel_id)))


def react(platform, store, prompt_id, reaction=Reaction.LIKE, *, user_id=MEMBER_ID, channel_id=CHANNEL_ID):
    use_case = ReactToPrompt(
        platform=platform, showings=store, reactions=store, journaling_channel_ids=JOURNALING_CHANNEL_IDS
    )
    request = ReactToPromptRequest(user_id=user_id, channel_id=channel_id, prompt_id=prompt_id, reaction=reaction)
    return asyncio.run(use_case.execute(request))


def card(store, prompt_id):
    return asyncio.run(GetPromptCard(reader=store).execute(GetPromptCardRequest(prompt_id=prompt_id)))


# --- /journalingprompt ----------------------------------------------------------


def test_shows_an_approved_prompt_and_records_where_and_for_whom(platform, store):
    prompt_id = add_prompt(store)

    assert show(platform, store) == prompt_id
    assert store.showings == [(prompt_id, CHANNEL_ID, MEMBER_ID)]


def test_shows_only_approved_prompts_of_the_channels_server(platform, store):
    add_prompt(store, status=PromptStatus.PENDING)
    add_prompt(store, status=PromptStatus.REJECTED)
    add_prompt(store, guild_id=OTHER_GUILD_ID, channel_id=ELSEWHERE_CHANNEL_ID)
    approved = add_prompt(store)

    assert {show(platform, store) for _ in range(3)} == {approved}


def test_says_so_when_the_server_has_no_approved_prompt(platform, store):
    add_prompt(store, status=PromptStatus.PENDING)

    assert show(platform, store) is None
    assert store.showings == []


def test_every_journaling_channel_of_a_server_shares_its_prompts(platform, store):
    prompt_id = add_prompt(store, channel_id=CHANNEL_ID)

    assert show(platform, store, channel_id=OTHER_CHANNEL_ID) == prompt_id


def test_a_channel_is_shown_every_prompt_before_any_comes_back(platform, store):
    first, second, third = add_prompt(store), add_prompt(store), add_prompt(store)

    shown = [show(platform, store, choose=random.choice) for _ in range(6)]

    assert sorted(shown[:3]) == [first, second, third]
    assert sorted(shown[3:]) == [first, second, third]


def test_the_pick_is_random_among_the_prompts_shown_least_in_the_channel(platform, store):
    _first, second, third = add_prompt(store), add_prompt(store), add_prompt(store)
    show(platform, store)  # first
    offered = []

    def choose(candidates):
        offered.append(list(candidates))
        return candidates[-1]

    assert show(platform, store, choose=choose) == third
    assert offered == [[second, third]]


def test_each_channel_counts_its_own_showings(platform, store):
    first, second = add_prompt(store), add_prompt(store)
    show(platform, store, channel_id=CHANNEL_ID)  # first, in CHANNEL

    assert show(platform, store, channel_id=OTHER_CHANNEL_ID) == first  # not yet shown in OTHER_CHANNEL
    assert show(platform, store, channel_id=CHANNEL_ID) == second


def test_a_prompt_approved_later_comes_up_next(platform, store):
    add_prompt(store)
    show(platform, store)
    later = add_prompt(store)

    assert show(platform, store) == later


def test_the_default_pick_is_random(platform, store):
    use_case = ShowPrompt(platform=platform, prompts=store, showings=store, journaling_channel_ids=JOURNALING_CHANNEL_IDS)
    assert use_case._choose is random.choice


@pytest.mark.parametrize("channel_id", [PLAIN_VOICE_CHANNEL_ID, TEXT_CHANNEL_ID, GONE_CHANNEL_ID])
def test_only_journaling_voice_channels_get_prompts(platform, store, channel_id):
    add_prompt(store)

    with pytest.raises(NotAJournalingChannel):
        show(platform, store, channel_id=channel_id)
    assert store.showings == []


@pytest.mark.parametrize(("user_id", "channel_id"), [(MEMBER_ID, HIDDEN_CHANNEL_ID), (STRANGER_ID, CHANNEL_ID)])
def test_a_member_who_cannot_see_the_channel_gets_no_prompt(platform, store, user_id, channel_id):
    add_prompt(store)

    with pytest.raises(CannotViewChannel):
        show(platform, store, user_id=user_id, channel_id=channel_id)


# --- Like and dislike -------------------------------------------------------------


def test_any_member_of_the_channel_can_react_to_a_prompt_posted_there(platform, store):
    prompt_id = add_prompt(store)
    show(platform, store, user_id=MEMBER_ID)

    react(platform, store, prompt_id, Reaction.LIKE, user_id=MEMBER_ID)
    react(platform, store, prompt_id, Reaction.DISLIKE, user_id=OTHER_MEMBER_ID)

    assert store.reactions == {(MEMBER_ID, prompt_id): Reaction.LIKE, (OTHER_MEMBER_ID, prompt_id): Reaction.DISLIKE}


def test_a_new_reaction_replaces_the_old_one(platform, store):
    prompt_id = add_prompt(store)
    show(platform, store)

    react(platform, store, prompt_id, Reaction.LIKE)
    react(platform, store, prompt_id, Reaction.DISLIKE)

    assert store.reactions == {(MEMBER_ID, prompt_id): Reaction.DISLIKE}


def test_a_member_can_only_react_to_a_prompt_posted_in_that_channel(platform, store):
    prompt_id = add_prompt(store)
    show(platform, store, channel_id=OTHER_CHANNEL_ID)

    for unknown in (prompt_id, 404):
        with pytest.raises(PromptNotShown):
            react(platform, store, unknown, channel_id=CHANNEL_ID)
    assert store.reactions == {}


def test_a_member_who_can_no_longer_see_the_channel_cannot_react(platform, store):
    prompt_id = add_prompt(store)
    show(platform, store)
    platform.hidden_from[CHANNEL_ID] = {MEMBER_ID}

    with pytest.raises(CannotViewChannel):
        react(platform, store, prompt_id)


def test_reactions_outside_a_journaling_channel_are_refused(platform, store):
    prompt_id = add_prompt(store)

    with pytest.raises(NotAJournalingChannel):
        react(platform, store, prompt_id, channel_id=PLAIN_VOICE_CHANNEL_ID)


# --- The card ---------------------------------------------------------------------


def test_the_card_shows_the_prompt_who_contributed_it_and_its_reactions(platform, store):
    prompt_id = add_prompt(store, text="Describe a place where you feel calm.", submitted_by=OTHER_MEMBER_ID)
    show(platform, store)
    react(platform, store, prompt_id, Reaction.LIKE, user_id=MEMBER_ID)
    react(platform, store, prompt_id, Reaction.LIKE, user_id=OTHER_MEMBER_ID)

    assert card(store, prompt_id) == PromptCard(
        prompt_id=prompt_id,
        guild_id=GUILD_ID,
        text="Describe a place where you feel calm.",
        submitted_by=OTHER_MEMBER_ID,
        likes=2,
        dislikes=0,
    )


@pytest.mark.parametrize("status", [PromptStatus.PENDING, PromptStatus.REJECTED])
def test_only_approved_prompts_have_a_card(store, status):
    prompt_id = add_prompt(store, status=status)

    for unknown in (prompt_id, 404):
        with pytest.raises(PromptNotFound):
            card(store, unknown)


# --- Journaling channels ----------------------------------------------------------


def channels(platform, user_id, guild_id=None):
    use_case = ListJournalingChannels(platform=platform, journaling_channel_ids=JOURNALING_CHANNEL_IDS)
    return asyncio.run(use_case.execute(ListJournalingChannelsRequest(user_id=user_id, guild_id=guild_id)))


def test_lists_the_journaling_voice_channels_a_member_can_see_by_name(platform):
    assert channels(platform, MEMBER_ID) == [
        JournalingChannel(OTHER_CHANNEL_ID, GUILD_ID, "evening pages"),
        JournalingChannel(ELSEWHERE_CHANNEL_ID, OTHER_GUILD_ID, "Morning pages"),
        JournalingChannel(CHANNEL_ID, GUILD_ID, "Quiet writing"),
    ]


def test_lists_the_channels_of_one_server(platform):
    assert [c.channel_id for c in channels(platform, MEMBER_ID, guild_id=OTHER_GUILD_ID)] == [ELSEWHERE_CHANNEL_ID]


def test_a_stranger_sees_no_channel(platform):
    assert channels(platform, STRANGER_ID) == []
