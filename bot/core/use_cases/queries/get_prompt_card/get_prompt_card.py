"""Features 2 to 4: a prompt's card, with how many members liked and disliked it."""

from bot.core.domain.errors import PromptNotFound
from bot.core.ports.driven.prompt_reader import PromptReader
from bot.core.ports.driving.queries.journaling import GetPromptCardRequest, GetPromptCardUseCase, PromptCard


class GetPromptCard(GetPromptCardUseCase):
    def __init__(self, *, reader: PromptReader) -> None:
        self._reader = reader

    async def execute(self, request: GetPromptCardRequest) -> PromptCard:
        card = await self._reader.get_card(request.prompt_id)
        if card is None:
            raise PromptNotFound  # Or not approved, which members need not know apart.
        return card
