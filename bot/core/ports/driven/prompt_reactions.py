"""Write side: port for recording what members thought of the prompts."""

from abc import ABC, abstractmethod

from bot.core.domain.prompt import Reaction


class PromptReactions(ABC):
    @abstractmethod
    async def record_reaction(self, *, user_id: int, prompt_id: int, reaction: Reaction) -> None:
        """Record the user's reaction to the prompt, and when they gave it.

        A user has at most one reaction to each prompt: a new one replaces it.
        """
