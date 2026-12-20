"""Discord UI for feature 7: /addjournalingprompt, a private card where a member writes a prompt and submits it.

/addjournalingprompt, in a journaling channel, answers with a card in the chat
that only the member sees (an ephemeral message), with three buttons:

- Add Prompt opens a pop-up form (a modal) with the prompt, filled with what
  the card shows. Sending the form puts the prompt on the card. (Discord can't
  show a text box inside a message, so the typing happens in the pop-up.)
- Submit Prompt, once the prompt is written, saves it as pending. Its review
  card appears in the admin channel of the server (review.py), and the card
  says it was sent.
- Dismiss throws the draft away.

The draft is kept in the card itself, as its embed's description, so nothing
is stored before Submit Prompt, and the card's buttons, which are
DynamicItems, keep working after a restart. The form is not a DynamicItem:
discord.py keeps it in memory, under a random custom ID, for MODAL_TIMEOUT. A
form left open longer than that, or across a restart, can't be sent; the card
keeps the draft, and Add Prompt opens a new form.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Self, cast

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.messages import client_of, refuse, report_failure
from bot.core.domain.errors import DomainError, NotAJournalingChannel
from bot.core.domain.prompt import TEXT_MAX_LENGTH
from bot.core.ports.driving.commands.curation import SubmitPromptRequest

MODAL_TIMEOUT = 60 * 60  # seconds: how long a member has to fill in the form
FORGET_AFTER = 10_000  # how many submitted cards SentDrafts remembers

ADD_EMOJI = "\N{MEMO}"
SUBMIT_EMOJI = "\N{INCOMING ENVELOPE}"
CARD_TITLE = "Your journaling prompt"
DISMISSED = "You dismissed this prompt. Use `/addjournalingprompt` to write another."


class Action(StrEnum):
    """What a button on the card does."""

    ADD = "add"
    SUBMIT = "submit"
    DISMISS = "dismiss"


@dataclass(frozen=True)
class Draft:
    """What the member has written so far. An empty string while there is nothing."""

    text: str = ""

    @classmethod
    def written(cls, text: str) -> Self:
        """The draft as the member wrote it, cleaned as SubmitPrompt will clean it."""
        return cls(text=text.strip())

    @classmethod
    def of(cls, message: discord.Message | None) -> Self:
        """The draft a card shows: its embed's description."""
        if message is None or not message.embeds:
            return cls()
        return cls(text=message.embeds[0].description or "")

    @property
    def complete(self) -> bool:
        return bool(self.text)


# --- /addjournalingprompt ----------------------------------------------------------


@app_commands.command(
    name="addjournalingprompt",
    description="Suggest a journaling prompt for this server. An admin reviews it first.",
)
@app_commands.guild_only()
async def add_prompt_command(interaction: discord.Interaction) -> None:
    channel_id = cast(int, interaction.channel_id)
    # Check the channel before the member writes their prompt, not after.
    # SubmitPrompt checks again, with the member's access.
    if channel_id not in client_of(interaction).journaling_channel_ids:
        await refuse(interaction, NotAJournalingChannel())
        return
    draft = Draft()
    await interaction.response.send_message(
        CARD_MESSAGE, embed=card_embed(draft), view=card_view(channel_id, draft), ephemeral=True
    )


# --- The card ----------------------------------------------------------------------

CARD_MESSAGE = (
    "Suggest a journaling prompt for this server. Click **Add Prompt** to write it, then **Submit Prompt** "
    "to send it to an admin for review. Only you can see this card."
)


def card_embed(draft: Draft) -> discord.Embed:
    """The prompt as members will see it, or a note that it is still to write."""
    embed = discord.Embed(title=CARD_TITLE, description=draft.text or None, colour=discord.Colour.blurple())
    if not draft.text:
        embed.add_field(name="Still to write", value="The prompt: click **Add Prompt**.", inline=False)
    embed.set_footer(text="An admin reviews it before members get it.")
    return embed


def card_view(channel_id: int, draft: Draft) -> discord.ui.View:
    """Add Prompt, Submit Prompt (once the prompt is written) and Dismiss."""
    view = discord.ui.View(timeout=None)
    view.add_item(CardButton(channel_id, Action.ADD))
    view.add_item(CardButton(channel_id, Action.SUBMIT, disabled=not draft.complete))
    view.add_item(CardButton(channel_id, Action.DISMISS))
    return view


SENT_MESSAGE = (
    "Thanks! Your prompt was sent for review. Once an admin approves it, members will start to get it "
    "from `/journalingprompt`."
)


def sent_embed(draft: Draft) -> discord.Embed:
    embed = discord.Embed(title=CARD_TITLE, description=draft.text, colour=discord.Colour.green())
    embed.set_footer(text="Sent for review.")
    return embed


BUTTONS: dict[Action, tuple[str, str | None, discord.ButtonStyle]] = {  # label, emoji, style
    Action.ADD: ("Add Prompt", ADD_EMOJI, discord.ButtonStyle.primary),
    Action.SUBMIT: ("Submit Prompt", SUBMIT_EMOJI, discord.ButtonStyle.success),
    Action.DISMISS: ("Dismiss", None, discord.ButtonStyle.secondary),
}


class CardButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"journaling:add:(?P<channel_id>[0-9]+):(?P<action>add|submit|dismiss)",
):
    """A button on the /addjournalingprompt card. Its custom ID carries the channel the prompt comes from."""

    def __init__(self, channel_id: int, action: Action, *, disabled: bool = False) -> None:
        label, emoji, style = BUTTONS[action]
        super().__init__(
            discord.ui.Button(
                label=label,
                emoji=emoji,
                style=style,
                disabled=disabled,
                custom_id=f"journaling:add:{channel_id}:{action.value}",
            )
        )
        self.channel_id = channel_id
        self.action = action

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["channel_id"]), Action(match["action"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            match self.action:
                case Action.ADD:
                    draft = Draft.of(interaction.message)
                    await interaction.response.send_modal(PromptModal(self.channel_id, draft))
                case Action.SUBMIT:
                    await submit(interaction, self.channel_id)
                case Action.DISMISS:
                    await interaction.response.edit_message(content=DISMISSED, embed=None, view=None)
        except Exception as error:
            await report_failure(interaction, error)


# --- The form ----------------------------------------------------------------------


class PromptModal(discord.ui.Modal, title="Add a journaling prompt"):
    """The pop-up form: the prompt, filled with the card's draft."""

    def __init__(self, channel_id: int, draft: Draft) -> None:
        super().__init__(timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            default=draft.text or None,
            placeholder="Such as: What is one small thing that made today better, and why?",
            min_length=1,
            max_length=TEXT_MAX_LENGTH,
        )
        self.add_item(
            discord.ui.Label(
                text="Prompt",
                description="A question or idea for members to write about, as they will read it.",
                component=self.text_input,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        # The form was opened from the card, so this edits the card.
        try:
            draft = Draft.written(self.text_input.value)
            await interaction.response.edit_message(
                content=CARD_MESSAGE, embed=card_embed(draft), view=card_view(self.channel_id, draft)
            )
        except Exception as error:
            await report_failure(interaction, error)


# --- Submit Prompt -----------------------------------------------------------------


class SentDrafts:
    """The cards whose Submit Prompt was clicked, so that a second click doesn't submit the prompt twice.

    Discord lets a member click again while the first click is handled. A card
    is claimed before its prompt is saved, and released only if saving fails.
    It remembers the last FORGET_AFTER cards; by then they have no buttons.
    """

    def __init__(self, forget_after: int = FORGET_AFTER) -> None:
        self._forget_after = forget_after
        self._message_ids: dict[int, None] = {}  # oldest first

    def claim(self, message_id: int) -> bool:
        """Claim the card for submitting. False if it was claimed already."""
        if message_id in self._message_ids:
            return False
        self._message_ids[message_id] = None
        if len(self._message_ids) > self._forget_after:
            del self._message_ids[next(iter(self._message_ids))]
        return True

    def release(self, message_id: int) -> None:
        self._message_ids.pop(message_id, None)


async def submit(interaction: discord.Interaction, channel_id: int) -> None:
    """Submit the card's prompt for review, then show on the card that it was sent."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    message = interaction.message
    sent_drafts = client_of(interaction).sent_drafts
    if message is None or not sent_drafts.claim(message.id):
        return  # Another click is submitting it, or has submitted it.
    draft = Draft.of(message)
    try:
        # main.py's PostReviewCards posts the review card too.
        await client_of(interaction).use_cases.submit_prompt.execute(
            SubmitPromptRequest(actor_id=interaction.user.id, channel_id=channel_id, text=draft.text)
        )
    except DomainError as error:
        sent_drafts.release(message.id)
        await refuse(interaction, error)  # The card keeps the draft, to fix and submit again.
        return
    except BaseException:
        sent_drafts.release(message.id)
        raise
    await interaction.edit_original_response(content=SENT_MESSAGE, embed=sent_embed(draft), view=None)
