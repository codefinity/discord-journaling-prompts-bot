"""The review card in the admin channel: posting it for every submitted prompt, and reviewing from it (no Discord)."""

import asyncio
import logging

import discord
import pytest

from bot.adapters.driving.discord.ui.messages import explain
from bot.adapters.driving.discord.ui.review import ReviewButton, check_admin_channels
from bot.core.domain.errors import NotAnAdmin, PromptNotPending
from bot.core.domain.prompt import PromptStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewPromptRequest, SubmitPromptRequest
from tests.discord_fakes import (
    FakeClient,
    FakeInteraction,
    FakeMessage,
    FakeTextChannel,
    FakeVoiceChannel,
    connect,
    fake_guild,
    http_error,
    mentions_nobody,
)
from tests.fakes import ADMIN_CHANNEL_ID, ADMIN_ID, CHANNEL_ID, MANAGER_ID, MEMBER_ID

TEXT = "Write a letter to yourself one year from now."


def submit(client, *, api=False):
    use_cases = client.api_use_cases if api else client.use_cases
    request = SubmitPromptRequest(actor_id=MEMBER_ID, channel_id=CHANNEL_ID, text=TEXT)
    return asyncio.run(use_cases.submit_prompt.execute(request))


def click(client, prompt_id, verdict, *, user_id=ADMIN_ID):
    interaction = FakeInteraction(client, user_id, channel_id=ADMIN_CHANNEL_ID, message=FakeMessage())
    asyncio.run(ReviewButton(prompt_id, verdict).callback(interaction))
    return interaction


def fields(embed):
    return [(field.name, field.value) for field in embed.fields]


# --- Posting the card --------------------------------------------------------------


@pytest.mark.parametrize("api", [False, True], ids=["discord", "api"])
def test_every_submitted_prompt_gets_a_review_card_in_the_admin_channel(platform, store, api):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID)
    client = connect(platform, store, admins)

    prompt_id = submit(client, api=api)

    [card] = admins.sent
    assert card.content == "A journaling prompt is waiting for review."
    assert (card.embed.description, card.embed.colour) == (TEXT, discord.Colour.gold())
    assert fields(card.embed) == [("Submitted in", f"<#{CHANNEL_ID}>"), ("Submitted by", f"<@{MEMBER_ID}>")]
    assert card.embed.footer.text.startswith(f"Prompt {prompt_id} · ")
    approve, reject = card.view.children
    assert (approve.custom_id, approve.item.label) == (f"journaling:review:{prompt_id}:approve", "Approve")
    assert (reject.custom_id, reject.item.label) == (f"journaling:review:{prompt_id}:reject", "Reject")
    assert mentions_nobody(card.allowed_mentions)


def test_without_an_admin_channel_the_prompt_waits_without_a_card(platform, store, caplog):
    client = connect(platform, store, admin_channel_ids=frozenset())

    prompt_id = submit(client)

    assert store.prompts[prompt_id].status is PromptStatus.PENDING
    assert f"Prompt {prompt_id} has no review card: its server has no admin channel" in caplog.text


def test_without_permissions_in_the_admin_channel_the_bot_posts_nothing_and_says_why(platform, store, caplog):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID, granted=("view_channel",))
    client = connect(platform, store, admins)

    prompt_id = submit(client)

    assert admins.sent == []
    assert prompt_id in store.prompts
    assert "lacks Send Messages, Embed Links in admin channel" in caplog.text


@pytest.mark.parametrize(
    ("error", "logged"),
    [
        (http_error(discord.Forbidden, 403, "Missing Access"), "Discord refused to let the bot post"),
        (http_error(discord.HTTPException, 500, "Server Error"), "Could not post the review card"),
    ],
)
def test_a_failure_to_post_is_logged_and_the_prompt_kept(platform, store, caplog, error, logged):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID)
    admins.fail_with = error
    client = connect(platform, store, admins)

    prompt_id = submit(client)

    assert store.prompts[prompt_id].status is PromptStatus.PENDING
    assert logged in caplog.text


# --- Reviewing from the card -------------------------------------------------------


@pytest.mark.parametrize(
    ("verdict", "status", "colour", "reviewed"),
    [
        (Verdict.APPROVE, PromptStatus.APPROVED, discord.Colour.green(), "Approved by"),
        (Verdict.REJECT, PromptStatus.REJECTED, discord.Colour.red(), "Rejected by"),
    ],
)
def test_an_admin_reviews_from_the_card_which_then_shows_the_review(platform, store, verdict, status, colour, reviewed):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    prompt_id = submit(client)

    interaction = click(client, prompt_id, verdict, user_id=ADMIN_ID)

    assert (store.prompts[prompt_id].status, store.prompts[prompt_id].reviewed_by) == (status, ADMIN_ID)
    [edit] = interaction.edits
    assert edit["content"] == f"A journaling prompt was {status}."
    assert edit["embed"].colour == colour
    assert (reviewed, f"<@{ADMIN_ID}>") in fields(edit["embed"])
    assert edit["view"] is None  # No more buttons: a review is final.
    assert interaction.followup.sent == []


def test_a_member_who_is_not_an_admin_cannot_review_from_the_card(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    prompt_id = submit(client)

    interaction = click(client, prompt_id, Verdict.APPROVE, user_id=MEMBER_ID)

    assert store.prompts[prompt_id].status is PromptStatus.PENDING
    assert interaction.edits == []
    assert interaction.followup.sent == [(explain(NotAnAdmin()), {"ephemeral": True})]


def test_a_card_reviewed_elsewhere_shows_that_review_when_clicked(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    prompt_id = submit(client)
    asyncio.run(  # through the API, by another admin
        client.api_use_cases.review_prompt.execute(
            ReviewPromptRequest(actor_id=MANAGER_ID, prompt_id=prompt_id, verdict=Verdict.APPROVE)
        )
    )

    interaction = click(client, prompt_id, Verdict.REJECT, user_id=ADMIN_ID)

    assert store.prompts[prompt_id].status is PromptStatus.APPROVED
    [edit] = interaction.edits
    assert ("Approved by", f"<@{MANAGER_ID}>") in fields(edit["embed"])
    assert edit["view"] is None
    assert interaction.followup.sent == [(explain(PromptNotPending(PromptStatus.APPROVED)), {"ephemeral": True})]


@pytest.mark.parametrize("verdict", list(Verdict))
def test_a_review_button_carries_its_prompt_and_verdict(verdict):
    custom_id = ReviewButton(7, verdict).custom_id
    match = ReviewButton.__discord_ui_compiled_template__.fullmatch(custom_id)

    button = asyncio.run(ReviewButton.from_custom_id(None, None, match))

    assert (button.prompt_id, button.verdict) == (7, verdict)


# --- Checking the setup at start-up ------------------------------------------------


def test_the_bot_logs_what_keeps_each_admin_channel_from_working(caplog):
    good, public, crowded, lacking = fake_guild(1, "Good"), fake_guild(2, "Public"), fake_guild(3, "Crowded"), fake_guild(4, "Lacking")
    lonely = fake_guild(5, "Lonely")
    channels = [
        FakeTextChannel(40, name="review", guild=good),
        FakeTextChannel(41, name="everyone-review", guild=public, everyone_can_view=True),
        FakeTextChannel(42, name="first", guild=crowded),
        FakeTextChannel(43, name="second", guild=crowded),
        FakeTextChannel(44, name="no-perms", guild=lacking, granted=("view_channel",)),
        FakeVoiceChannel(10, guild=good),
        FakeVoiceChannel(11, guild=lonely),
    ]
    client = FakeClient(channels, journaling_channel_ids=frozenset({10, 11}), admin_channel_ids=frozenset({40, 41, 42, 43, 44, 45}))

    with caplog.at_level(logging.INFO):
        check_admin_channels(client)

    assert "Admins review prompts in 'review' in 'Good'" in caplog.text
    assert "Admin channel 'everyone-review' in 'Public' is visible to @everyone" in caplog.text
    assert "'Crowded' has more than one admin channel: the bot uses 'first', and ignores 'second'" in caplog.text
    assert "lacks Send Messages, Embed Links in admin channel 44" in caplog.text
    assert "Admin channel 45 in ADMIN_CHANNEL_IDS is not a text channel the bot can see" in caplog.text
    assert "'Lonely' has no admin channel" in caplog.text
    assert "'Good' has no admin channel" not in caplog.text
