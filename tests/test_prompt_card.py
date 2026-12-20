"""/journalingprompt and the prompt card's Like and Dislike, through the real use cases (no Discord)."""

import asyncio

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.messages import explain
from bot.adapters.driving.discord.ui.prompt import (
    CARD_TITLE,
    NO_PROMPTS,
    ReactionButton,
    journaling_prompt_command,
    reaction_message,
)
from bot.core.domain.errors import CannotViewChannel, NotAJournalingChannel, PromptNotShown
from bot.core.domain.prompt import PromptStatus, Reaction
from tests.discord_fakes import FakeInteraction, FakeMessage, connect, mentions_nobody
from tests.fakes import (
    CHANNEL_ID,
    HIDDEN_CHANNEL_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    PLAIN_VOICE_CHANNEL_ID,
    add_prompt,
)


def use_command(client, *, user_id=MEMBER_ID, channel_id=CHANNEL_ID):
    interaction = FakeInteraction(client, user_id, channel_id=channel_id)
    asyncio.run(journaling_prompt_command.callback(interaction))
    return interaction


def click(client, prompt_id, reaction, *, user_id=MEMBER_ID, channel_id=CHANNEL_ID):
    interaction = FakeInteraction(client, user_id, channel_id=channel_id, message=FakeMessage())
    asyncio.run(ReactionButton(prompt_id, reaction).callback(interaction))
    return interaction


def labels(view):
    return [button.item.label for button in view.children]


# --- /journalingprompt -----------------------------------------------------------


def test_the_command_has_no_options():
    tree = app_commands.CommandTree(discord.Client(intents=discord.Intents.none()))

    assert journaling_prompt_command.to_dict(tree)["options"] == []


def test_posts_a_card_with_a_prompt_for_everyone_in_the_channel(platform, store):
    prompt_id = add_prompt(store, text="What are three things you noticed today?", submitted_by=OTHER_MEMBER_ID)

    [(content, options)] = use_command(connect(platform, store)).response.sent

    assert content is None
    assert options.get("ephemeral", False) is False  # public: the channel journals together
    embed = options["embed"]
    assert (embed.title, embed.description) == (CARD_TITLE, "What are three things you noticed today?")
    assert [(field.name, field.value) for field in embed.fields] == [("Contributed by", f"<@{OTHER_MEMBER_ID}>")]
    like, dislike = options["view"].children
    assert (like.custom_id, like.item.label) == (f"journaling:react:{prompt_id}:like", "Like")
    assert (dislike.custom_id, dislike.item.label) == (f"journaling:react:{prompt_id}:dislike", "Dislike")
    assert mentions_nobody(options["allowed_mentions"])
    assert store.showings == [(prompt_id, CHANNEL_ID, MEMBER_ID)]


def test_the_card_shows_how_many_liked_and_disliked_the_prompt(platform, store):
    prompt_id = add_prompt(store)
    store.reactions = {(OTHER_MEMBER_ID, prompt_id): Reaction.LIKE, (MEMBER_ID, prompt_id): Reaction.LIKE}

    [(_, options)] = use_command(connect(platform, store)).response.sent

    assert labels(options["view"]) == ["Like (2)", "Dislike"]


def test_tells_only_the_member_when_the_server_has_no_prompt_yet(platform, store):
    add_prompt(store, status=PromptStatus.PENDING)

    assert use_command(connect(platform, store)).response.sent == [(NO_PROMPTS, {"ephemeral": True})]


def test_refuses_privately_outside_a_journaling_channel(platform, store):
    add_prompt(store)

    interaction = use_command(connect(platform, store), channel_id=PLAIN_VOICE_CHANNEL_ID)

    assert interaction.response.sent == [(explain(NotAJournalingChannel()), {"ephemeral": True})]
    assert store.showings == []


def test_refuses_privately_a_member_who_cannot_see_the_channel(platform, store):
    add_prompt(store)

    interaction = use_command(connect(platform, store), channel_id=HIDDEN_CHANNEL_ID)

    assert interaction.response.sent == [(explain(CannotViewChannel()), {"ephemeral": True})]


# --- Like and Dislike --------------------------------------------------------------


def test_a_reaction_is_recorded_the_card_redrawn_and_the_member_told_alone(platform, store):
    prompt_id = add_prompt(store)
    client = connect(platform, store)
    use_command(client, user_id=MEMBER_ID)

    interaction = click(client, prompt_id, Reaction.LIKE, user_id=OTHER_MEMBER_ID)

    assert store.reactions == {(OTHER_MEMBER_ID, prompt_id): Reaction.LIKE}
    assert interaction.response.deferred == {}
    [edit] = interaction.edits
    assert labels(edit["view"]) == ["Like (1)", "Dislike"]
    assert edit["embed"].title == CARD_TITLE
    assert interaction.followup.sent == [(reaction_message(Reaction.LIKE), {"ephemeral": True})]


def test_changing_ones_mind_moves_the_count(platform, store):
    prompt_id = add_prompt(store)
    client = connect(platform, store)
    use_command(client)

    click(client, prompt_id, Reaction.LIKE)
    interaction = click(client, prompt_id, Reaction.DISLIKE)

    assert labels(interaction.edits[0]["view"]) == ["Like", "Dislike (1)"]
    assert interaction.followup.sent == [(reaction_message(Reaction.DISLIKE), {"ephemeral": True})]


def test_a_reaction_to_a_prompt_not_posted_in_the_channel_is_refused(platform, store):
    prompt_id = add_prompt(store)
    client = connect(platform, store)
    use_command(client, channel_id=OTHER_CHANNEL_ID)

    interaction = click(client, prompt_id, Reaction.LIKE, channel_id=CHANNEL_ID)

    assert store.reactions == {}
    assert interaction.edits == []
    assert interaction.followup.sent == [(explain(PromptNotShown()), {"ephemeral": True})]


def test_an_unexpected_failure_is_reported_to_the_member(platform, store):
    client = connect(platform, store)
    client.use_cases = None  # every use case call now fails

    interaction = click(client, 1, Reaction.LIKE)

    assert interaction.followup.sent == [("Something went wrong. Please try again.", {"ephemeral": True})]
