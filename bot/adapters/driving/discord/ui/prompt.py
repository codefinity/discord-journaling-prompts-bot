"""Discord UI for features 1 to 6: /journalingprompt, and the prompt card with Like and Dislike.

/journalingprompt, in the chat of a journaling voice channel, posts a card with
a random approved prompt of the server, for everyone in the channel: people in
a voice channel journal together. Each member's Like or Dislike is their own;
the card shows how many members liked and disliked the prompt, never who, and
tells the member who clicked, privately, what they chose.

The buttons are DynamicItems whose custom ID carries the prompt and the
reaction; setup_hook registers them, so they keep working after a restart. Do
not call stop() on these views after sending them: discord.py's view store
keeps no view made only of DynamicItems, and removing one can unregister its
DynamicItems for every message.
"""

import re
from typing import Any, Self, cast

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.messages import client_of, refuse, report_failure
from bot.core.domain.errors import DomainError
from bot.core.domain.prompt import Reaction
from bot.core.ports.driving.commands.journaling import ReactToPromptRequest, ShowPromptRequest
from bot.core.ports.driving.queries.journaling import GetPromptCardRequest, PromptCard

PROMPT_EMOJI = "\N{WRITING HAND}"
LIKE_EMOJI = "\N{THUMBS UP SIGN}"
DISLIKE_EMOJI = "\N{THUMBS DOWN SIGN}"

CARD_TITLE = f"{PROMPT_EMOJI} Journaling prompt"
NO_PROMPTS = (
    "This server has no journaling prompts yet. Suggest one with `/addjournalingprompt`: "
    "once an admin approves it, `/journalingprompt` can post it."
)


# --- /journalingprompt -----------------------------------------------------------


@app_commands.command(
    name="journalingprompt",
    description="Post a random journaling prompt in this channel, for everyone here to write about.",
)
@app_commands.guild_only()
async def journaling_prompt_command(interaction: discord.Interaction) -> None:
    await show_prompt(interaction, cast(int, interaction.channel_id))


async def show_prompt(interaction: discord.Interaction, channel_id: int) -> None:
    """Post a prompt of the channel's server for everyone in the channel, or tell the member, alone, why not."""
    # No defer: a deferred reply's first message takes the defer's visibility,
    # and the card is public while a refusal is private. The work, a few
    # cached lookups and three small queries, fits Discord's 3 seconds.
    use_cases = client_of(interaction).use_cases
    try:
        prompt_id = await use_cases.show_prompt.execute(
            ShowPromptRequest(user_id=interaction.user.id, channel_id=channel_id)
        )
        card = (
            None
            if prompt_id is None
            else await use_cases.get_prompt_card.execute(GetPromptCardRequest(prompt_id=prompt_id))
        )
    except DomainError as error:
        await refuse(interaction, error)
        return

    if card is None:
        await interaction.response.send_message(NO_PROMPTS, ephemeral=True)
        return
    await interaction.response.send_message(
        embed=prompt_embed(card), view=prompt_view(card), allowed_mentions=discord.AllowedMentions.none()
    )


# --- The prompt card, with Like and Dislike --------------------------------------


def prompt_embed(card: PromptCard) -> discord.Embed:
    """The prompt and who contributed it. A mention in an embed never notifies anyone."""
    embed = discord.Embed(title=CARD_TITLE, description=card.text, colour=discord.Colour.blurple())
    embed.add_field(name="Contributed by", value=f"<@{card.submitted_by}>")
    embed.set_footer(text="Like or dislike this prompt. The card shows how many did, never who.")
    return embed


def prompt_view(card: PromptCard) -> discord.ui.View:
    """Like and Dislike, each with how many members chose it."""
    view = discord.ui.View(timeout=None)
    view.add_item(ReactionButton(card.prompt_id, Reaction.LIKE, count=card.likes))
    view.add_item(ReactionButton(card.prompt_id, Reaction.DISLIKE, count=card.dislikes))
    return view


def reaction_label(reaction: Reaction, count: int) -> str:
    name = "Like" if reaction is Reaction.LIKE else "Dislike"
    return f"{name} ({count})" if count else name


class ReactionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"journaling:react:(?P<prompt_id>[0-9]+):(?P<reaction>like|dislike)",
):
    """Records the member's Like or Dislike of a prompt, and redraws its card with the new counts."""

    def __init__(self, prompt_id: int, reaction: Reaction, *, count: int = 0) -> None:
        is_like = reaction is Reaction.LIKE
        super().__init__(
            discord.ui.Button(
                label=reaction_label(reaction, count),
                emoji=LIKE_EMOJI if is_like else DISLIKE_EMOJI,
                style=discord.ButtonStyle.secondary,
                custom_id=f"journaling:react:{prompt_id}:{reaction.value}",
            )
        )
        self.prompt_id = prompt_id
        self.reaction = reaction

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["prompt_id"]), Reaction(match["reaction"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            await react(interaction, self.prompt_id, self.reaction)
        except Exception as error:
            await report_failure(interaction, error)


async def react(interaction: discord.Interaction, prompt_id: int, reaction: Reaction) -> None:
    """Record the member's reaction, redraw the card with the new counts, and tell them, alone, what they chose."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    use_cases = client_of(interaction).use_cases
    try:
        await use_cases.react_to_prompt.execute(
            ReactToPromptRequest(
                user_id=interaction.user.id,
                channel_id=cast(int, interaction.channel_id),
                prompt_id=prompt_id,
                reaction=reaction,
            )
        )
        card = await use_cases.get_prompt_card.execute(GetPromptCardRequest(prompt_id=prompt_id))
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.edit_original_response(embed=prompt_embed(card), view=prompt_view(card))
    await interaction.followup.send(reaction_message(reaction), ephemeral=True)


def reaction_message(reaction: Reaction) -> str:
    chosen = "liked" if reaction is Reaction.LIKE else "disliked"
    return f"You {chosen} this prompt. Only you can see this. You can change your mind with the other button."
