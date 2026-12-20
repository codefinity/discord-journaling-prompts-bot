"""/addjournalingprompt: the private card with Add Prompt, Submit Prompt and Dismiss, and its pop-up form (no Discord)."""

import asyncio

import discord
import pytest
from discord import app_commands

from bot.adapters.driving.discord.ui.add_prompt import (
    CARD_MESSAGE,
    CARD_TITLE,
    DISMISSED,
    MODAL_TIMEOUT,
    SENT_MESSAGE,
    Action,
    CardButton,
    Draft,
    PromptModal,
    SentDrafts,
    add_prompt_command,
    card_embed,
)
from bot.adapters.driving.discord.ui.messages import explain
from bot.core.domain.errors import CannotViewChannel, NotAJournalingChannel
from bot.core.domain.prompt import TEXT_MAX_LENGTH, PromptStatus
from tests.discord_fakes import FakeInteraction, FakeMessage, FakeTextChannel, connect
from tests.fakes import ADMIN_CHANNEL_ID, CHANNEL_ID, GUILD_ID, HIDDEN_CHANNEL_ID, MEMBER_ID, PLAIN_VOICE_CHANNEL_ID

EMPTY = Draft()
DRAFT = Draft(text="What would make tomorrow a good day?\nWhat can you do tonight to help?")


def use_command(client, channel_id=CHANNEL_ID):
    interaction = FakeInteraction(client, MEMBER_ID, channel_id=channel_id)
    asyncio.run(add_prompt_command.callback(interaction))
    return interaction


def card(draft=EMPTY, message_id=5000):
    """The card as Discord hands it back with a click on one of its buttons."""
    return FakeMessage(message_id, embeds=[card_embed(draft)])


def buttons(view):
    return {button.action: button for button in view.children}


def click(client, action, message, *, channel_id=CHANNEL_ID):
    interaction = FakeInteraction(client, MEMBER_ID, channel_id=channel_id, message=message)
    asyncio.run(CardButton(channel_id, action).callback(interaction))
    return interaction


def send_form(client, message, text):
    async def run():
        modal = PromptModal(CHANNEL_ID, Draft.of(message))
        modal.text_input._value = text  # discord.py fills the input from the member's answer.
        await modal.on_submit(interaction)

    interaction = FakeInteraction(client, MEMBER_ID, channel_id=CHANNEL_ID, message=message)
    asyncio.run(run())
    return interaction


# --- /addjournalingprompt: the card ------------------------------------------------


def test_the_command_has_no_options():
    tree = app_commands.CommandTree(discord.Client(intents=discord.Intents.none()))

    assert add_prompt_command.to_dict(tree)["options"] == []


def test_the_command_outside_a_journaling_channel_is_refused(platform, store):
    interaction = use_command(connect(platform, store), PLAIN_VOICE_CHANNEL_ID)

    assert interaction.response.sent == [(explain(NotAJournalingChannel()), {"ephemeral": True})]


def test_the_command_shows_a_private_card_with_add_submit_and_dismiss(platform, store):
    [(content, options)] = use_command(connect(platform, store)).response.sent

    assert options["ephemeral"] is True
    assert content == CARD_MESSAGE
    embed = options["embed"]
    assert (embed.title, embed.description) == (CARD_TITLE, None)
    assert [(field.name, field.value) for field in embed.fields] == [
        ("Still to write", "The prompt: click **Add Prompt**.")
    ]
    found = buttons(options["view"])
    assert [(action, button.item.label) for action, button in found.items()] == [
        (Action.ADD, "Add Prompt"),
        (Action.SUBMIT, "Submit Prompt"),
        (Action.DISMISS, "Dismiss"),
    ]
    assert [button.custom_id for button in found.values()] == [
        f"journaling:add:{CHANNEL_ID}:{action}" for action in Action
    ]
    assert found[Action.SUBMIT].item.disabled is True  # Nothing to submit yet.
    assert store.prompts == {}


# --- Add Prompt: the pop-up form ---------------------------------------------------


def test_add_prompt_opens_a_form_for_the_prompt(platform, store):
    client = connect(platform, store)

    modal = click(client, Action.ADD, card()).response.modal
    another = click(client, Action.ADD, card()).response.modal

    assert isinstance(modal, PromptModal)
    assert (modal.channel_id, modal.title, modal.timeout) == (CHANNEL_ID, "Add a journaling prompt", MODAL_TIMEOUT)
    assert [label.text for label in modal.children] == ["Prompt"]
    assert (modal.text_input.min_length, modal.text_input.max_length) == (1, TEXT_MAX_LENGTH)
    assert modal.text_input.style is discord.TextStyle.paragraph  # line breaks allowed
    assert modal.text_input.default is None
    # discord.py keeps open forms by custom ID, so two forms must not share one.
    assert modal.custom_id != another.custom_id


def test_the_form_opens_with_what_the_card_shows(platform, store):
    modal = click(connect(platform, store), Action.ADD, card(DRAFT)).response.modal

    assert modal.text_input.default == DRAFT.text


def test_sending_the_form_puts_the_prompt_on_the_card_and_saves_nothing_yet(platform, store):
    interaction = send_form(connect(platform, store), card(), "  What are you looking forward to?\n")

    edited = interaction.response.edited
    assert edited["content"] == CARD_MESSAGE
    assert (edited["embed"].description, edited["embed"].fields) == ("What are you looking forward to?", [])
    assert buttons(edited["view"])[Action.SUBMIT].item.disabled is False
    assert store.prompts == {}


def test_a_prompt_of_only_spaces_stays_to_write(platform, store):
    interaction = send_form(connect(platform, store), card(), "   ")

    edited = interaction.response.edited
    assert edited["embed"].description is None
    assert edited["embed"].fields[0].name == "Still to write"
    assert buttons(edited["view"])[Action.SUBMIT].item.disabled is True


# --- Submit Prompt and Dismiss -----------------------------------------------------


def test_submit_saves_the_prompt_and_posts_its_review_card(platform, store):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID)
    client = connect(platform, store, admins)

    interaction = click(client, Action.SUBMIT, card(DRAFT))

    [prompt] = store.prompts.values()
    assert (prompt.guild_id, prompt.channel_id, prompt.submitted_by) == (GUILD_ID, CHANNEL_ID, MEMBER_ID)
    assert (prompt.text, prompt.status) == (DRAFT.text, PromptStatus.PENDING)
    [review_card] = admins.sent
    assert review_card.embed.description == DRAFT.text
    [edit] = interaction.edits
    assert (edit["content"], edit["view"]) == (SENT_MESSAGE, None)  # No more buttons.
    assert (edit["embed"].description, edit["embed"].colour) == (DRAFT.text, discord.Colour.green())
    assert interaction.followup.sent == []


def test_a_refused_prompt_stays_on_the_card_to_submit_again(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    draft_card = card(DRAFT)

    refused = click(client, Action.SUBMIT, draft_card, channel_id=HIDDEN_CHANNEL_ID)  # MEMBER can't see it.

    assert store.prompts == {}
    assert refused.edits == []  # The card keeps the draft.
    assert refused.followup.sent == [(explain(CannotViewChannel()), {"ephemeral": True})]

    platform.hidden_from.clear()  # Now they can.
    click(client, Action.SUBMIT, draft_card, channel_id=HIDDEN_CHANNEL_ID)
    assert len(store.prompts) == 1


def test_a_second_click_on_submit_does_not_submit_the_prompt_twice(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    draft_card = card(DRAFT)

    first = click(client, Action.SUBMIT, draft_card)
    second = click(client, Action.SUBMIT, draft_card)

    assert len(store.prompts) == 1
    assert (len(first.edits), second.edits, second.followup.sent) == (1, [], [])


def test_dismiss_throws_the_draft_away(platform, store):
    interaction = click(connect(platform, store), Action.DISMISS, card(DRAFT))

    assert interaction.response.edited == {"content": DISMISSED, "embed": None, "view": None}
    assert store.prompts == {}


def test_sent_drafts_forget_the_oldest():
    sent = SentDrafts(forget_after=2)

    assert [sent.claim(1), sent.claim(1), sent.claim(2), sent.claim(3)] == [True, False, True, True]
    assert sent.claim(1) is True  # Forgotten: by then its card has no buttons.
    sent.release(3)
    assert sent.claim(3) is True


# --- The card's buttons and draft --------------------------------------------------


@pytest.mark.parametrize("action", list(Action))
def test_a_card_button_carries_its_channel_and_action(action):
    custom_id = CardButton(CHANNEL_ID, action).custom_id
    match = CardButton.__discord_ui_compiled_template__.fullmatch(custom_id)

    button = asyncio.run(CardButton.from_custom_id(None, None, match))

    assert (button.channel_id, button.action) == (CHANNEL_ID, action)


def test_a_card_holds_its_draft():
    assert Draft.of(card(DRAFT)) == DRAFT
    assert Draft.of(card()) == Draft()
    assert Draft.of(None) == Draft()
