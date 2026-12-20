"""Replies and error handling shared by the Discord UI."""

import logging
from typing import TYPE_CHECKING, cast

import discord

from bot.core.domain.errors import (
    CannotViewChannel,
    DomainError,
    InvalidPromptText,
    NotAJournalingChannel,
    NotAnAdmin,
    PromptNotFound,
    PromptNotPending,
    PromptNotShown,
)
from bot.core.domain.prompt import TEXT_MAX_LENGTH

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import JournalingClient

log = logging.getLogger(__name__)


def client_of(interaction: discord.Interaction) -> "JournalingClient":
    return cast("JournalingClient", interaction.client)


def explain(error: DomainError) -> str:
    """Tell the member, in plain words, why the bot refused."""
    match error:
        case NotAJournalingChannel():
            return (
                "This isn't a journaling channel. Use `/journalingprompt` and `/addjournalingprompt` "
                "in the chat of one of this server's journaling voice channels."
            )
        case CannotViewChannel():
            return "You can't see this channel, so I can't give you its prompts or take yours."
        case PromptNotFound():
            return "I couldn't find that prompt."
        case PromptNotShown():
            return "You can only react to prompts posted in this channel."
        case InvalidPromptText():
            return f"The prompt must be 1 to {TEXT_MAX_LENGTH} characters long, and not only spaces."
        case NotAnAdmin():
            return (
                "Only admins can review prompts: members who can see this server's admin channel, "
                "or who have the Manage Server permission."
            )
        case PromptNotPending(status=status):
            return f"That prompt has already been {status}."
        case _:
            return "I couldn't do that."


async def reply(interaction: discord.Interaction, message: str) -> None:
    """Send a reply only the member can see, whether or not the interaction was answered yet."""
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


async def refuse(interaction: discord.Interaction, error: DomainError) -> None:
    await reply(interaction, explain(error))


async def report_failure(interaction: discord.Interaction, error: Exception) -> None:
    """Log an unexpected error and tell the member something went wrong."""
    log.error("Handling an interaction failed", exc_info=error)
    try:
        await reply(interaction, "Something went wrong. Please try again.")
    except discord.HTTPException:
        log.warning("Could not tell the member that something went wrong", exc_info=True)
