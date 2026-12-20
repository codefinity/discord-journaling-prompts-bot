"""Query ports for the review card and the API: what submitters and admins can see of the prompts."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.prompt import PromptStatus


@dataclass(frozen=True)
class ListGuildPromptsRequest:
    actor_id: int
    guild_id: int
    status: PromptStatus | None = None
    """Only the prompts with this status, or all of them if None."""


@dataclass(frozen=True)
class ListMyPromptsRequest:
    actor_id: int


@dataclass(frozen=True)
class GetReviewCardRequest:
    actor_id: int
    prompt_id: int


@dataclass(frozen=True)
class PromptSummary:
    """A prompt with its review and how members took it."""

    prompt_id: int
    guild_id: int
    channel_id: int
    text: str
    status: PromptStatus
    submitted_by: int
    submitted_at: datetime  # UTC
    reviewed_by: int | None
    reviewed_at: datetime | None  # UTC
    times_shown: int
    """How many times it was posted in a journaling channel."""
    likes: int
    dislikes: int


@dataclass(frozen=True)
class ReviewCard:
    """A prompt as admins see it on its review card, in their server's admin channel."""

    prompt: PromptSummary
    admin_channel_id: int | None
    """Where the card goes: the admin channel of the prompt's server, or None if it has none."""


class ListGuildPromptsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListGuildPromptsRequest) -> list[PromptSummary]:
        """Return the server's prompts, oldest first, for an admin.

        Raises NotAnAdmin unless the member is an admin of the server (can see
        its admin channel, or has Manage Server).
        """


class ListMyPromptsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListMyPromptsRequest) -> list[PromptSummary]:
        """Return the prompts the member submitted, oldest first, so they can follow their review."""


class GetReviewCardUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetReviewCardRequest) -> ReviewCard:
        """Return the prompt's review card, for the member who submitted it or an admin of its server.

        Raises PromptNotFound if there is no such prompt, or the member is neither.
        """
