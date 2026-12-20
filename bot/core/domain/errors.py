"""Errors for requests the bot refuses because they break a business rule.

The driving adapters turn each of these into a reply: the Discord adapter into
a message for the member, the API into an HTTP status and a message.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bot.core.domain.prompt import PromptStatus


class DomainError(Exception):
    """Base class for requests the bot refuses."""


class InvalidPromptText(DomainError):
    """The prompt's text is blank or too long."""


class NotAJournalingChannel(DomainError):
    """The channel is not one of the journaling voice channels, or the bot cannot see it."""


class CannotViewChannel(DomainError):
    """The member is not in the channel's server, or cannot see the channel."""


class NotAnAdmin(DomainError):
    """Only an admin may review prompts: a member who can see the server's admin channel, or has Manage Server."""


class PromptNotFound(DomainError):
    """There is no prompt with this ID (or none this member may see)."""


class PromptNotPending(DomainError):
    """The prompt has already been approved or rejected, and a review is final."""

    def __init__(self, status: "PromptStatus") -> None:
        super().__init__(status)
        self.status = status


class PromptNotShown(DomainError):
    """The member reacted to a prompt that was never shown in that channel."""
