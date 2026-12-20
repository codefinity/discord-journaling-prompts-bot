"""Read side: port for the read models the queries return.

The implementation reads the tables the write side keeps, with plain SQL, and
returns read models straight from the rows: no domain entities, and nothing is
ever changed (see docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.domain.prompt import PromptStatus
from bot.core.ports.driving.queries.curation import PromptSummary
from bot.core.ports.driving.queries.journaling import PromptCard


class PromptReader(ABC):
    @abstractmethod
    async def get_card(self, prompt_id: int) -> PromptCard | None:
        """Return the approved prompt with its likes and dislikes, or None if there is no such approved prompt."""

    @abstractmethod
    async def get_summary(self, prompt_id: int) -> PromptSummary | None:
        """Return the prompt with its review and reactions, or None if there is no such prompt."""

    @abstractmethod
    async def list_for_guild(self, guild_id: int, status: PromptStatus | None = None) -> list[PromptSummary]:
        """Return the server's prompts, with that status if one is given, oldest first."""

    @abstractmethod
    async def list_submitted_by(self, user_id: int) -> list[PromptSummary]:
        """Return the prompts the user submitted, in every server, oldest first."""
