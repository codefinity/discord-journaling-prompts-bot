"""Write side: port for recording each time a prompt is posted in a journaling channel."""

from abc import ABC, abstractmethod


class PromptShowings(ABC):
    @abstractmethod
    async def record(self, *, prompt_id: int, channel_id: int, requested_by: int) -> None:
        """Record that the prompt was posted in the channel now, at the member's request."""

    @abstractmethod
    async def was_shown_in(self, *, prompt_id: int, channel_id: int) -> bool:
        """Return whether the prompt has ever been posted in the channel."""
