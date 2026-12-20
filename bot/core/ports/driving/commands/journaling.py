"""Command ports for features 1 to 6: a member asks for a journaling prompt, and likes or dislikes it."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.prompt import Reaction


@dataclass(frozen=True)
class ShowPromptRequest:
    user_id: int
    """The member who used /journalingprompt."""
    channel_id: int
    """The journaling voice channel it was used in. The prompt comes from that channel's server."""


@dataclass(frozen=True)
class ReactToPromptRequest:
    user_id: int
    channel_id: int
    """The channel of the card the member clicked."""
    prompt_id: int
    reaction: Reaction


class ShowPromptUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ShowPromptRequest) -> int | None:
        """Pick an approved prompt of the channel's server at random, record that it was shown there, and return its ID.

        The pick is among the prompts shown the fewest times in that channel,
        so the channel sees every prompt before any comes back. Return None if
        the server has no approved prompt yet. Raises NotAJournalingChannel,
        and CannotViewChannel unless the member can see the channel.
        """


class ReactToPromptUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReactToPromptRequest) -> None:
        """Record that the member liked or disliked a prompt. A new reaction replaces the old one.

        Raises NotAJournalingChannel, CannotViewChannel unless the member can
        see the channel, and PromptNotShown unless the prompt was shown there.
        """
