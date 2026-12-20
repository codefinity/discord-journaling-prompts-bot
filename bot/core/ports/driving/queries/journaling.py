"""Query ports for features 1 to 6: what a prompt's card shows, and where members can use the bot."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class GetPromptCardRequest:
    prompt_id: int


@dataclass(frozen=True)
class ListJournalingChannelsRequest:
    user_id: int
    guild_id: int | None = None
    """Only the channels of this server, or of every server if None."""


@dataclass(frozen=True)
class PromptCard:
    """An approved prompt as members see it on its card, in a journaling channel's chat."""

    prompt_id: int
    guild_id: int
    text: str
    submitted_by: int
    """The Discord user ID of the member who contributed it."""
    likes: int
    dislikes: int


@dataclass(frozen=True)
class JournalingChannel:
    """A journaling voice channel a member can use the bot in."""

    channel_id: int
    guild_id: int
    name: str


class GetPromptCardUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetPromptCardRequest) -> PromptCard:
        """Return the prompt's card, with how many members liked and disliked it.

        Raises PromptNotFound unless the prompt exists and is approved.
        """


class ListJournalingChannelsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListJournalingChannelsRequest) -> list[JournalingChannel]:
        """Return the journaling channels the member can see, sorted by name."""
