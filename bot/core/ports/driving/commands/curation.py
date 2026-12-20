"""Command ports for /addjournalingprompt, the review card and the API: submitting prompts, and approving or rejecting them."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.prompt import Verdict


@dataclass(frozen=True)
class SubmitPromptRequest:
    actor_id: int
    """The member submitting the prompt: who used /addjournalingprompt, or whom the API's Discord token identified."""
    channel_id: int
    """A journaling channel the member can see. The prompt is for that channel's server."""
    text: str


@dataclass(frozen=True)
class ReviewPromptRequest:
    actor_id: int
    """The member reviewing the prompt: who clicked the review card, or whom the API's token identified."""
    prompt_id: int
    verdict: Verdict


class SubmitPromptUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SubmitPromptRequest) -> int:
        """Save the prompt for the channel's server as pending, and return its ID.

        Raises NotAJournalingChannel, CannotViewChannel unless the member can
        see the channel, and InvalidPromptText.
        """


class ReviewPromptUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReviewPromptRequest) -> None:
        """Approve the prompt, so members start to be shown it, or reject it.

        Raises PromptNotFound, NotAnAdmin unless the member is an admin of the
        prompt's server (can see its admin channel, or has Manage Server), and
        PromptNotPending if it has already been reviewed.
        """
