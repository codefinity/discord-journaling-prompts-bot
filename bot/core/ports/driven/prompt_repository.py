"""Write side: port for storing prompts and their review.

The commands use it. Queries read through PromptReader instead (see
docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.domain.prompt import NewPrompt, Prompt, PromptUsage


class PromptRepository(ABC):
    @abstractmethod
    async def add(self, prompt: NewPrompt) -> int:
        """Save a newly submitted prompt as pending, record when it was submitted, and return its ID."""

    @abstractmethod
    async def get(self, prompt_id: int) -> Prompt | None:
        """Return the prompt, or None if there is none with this ID."""

    @abstractmethod
    async def save_review(self, prompt: Prompt) -> bool:
        """Save the prompt's status and reviewer, and record that it was reviewed now.

        Return False, and change nothing, if the stored prompt is no longer
        pending: another admin reviewed it first.
        """

    @abstractmethod
    async def usage_in(self, *, guild_id: int, channel_id: int) -> list[PromptUsage]:
        """Return every approved prompt of the server, with how many times it was shown in the channel."""
