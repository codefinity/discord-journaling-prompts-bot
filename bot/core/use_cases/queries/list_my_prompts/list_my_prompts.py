"""API: a member lists the prompts they submitted, to follow their review."""

from bot.core.ports.driven.prompt_reader import PromptReader
from bot.core.ports.driving.queries.curation import ListMyPromptsRequest, ListMyPromptsUseCase, PromptSummary


class ListMyPrompts(ListMyPromptsUseCase):
    def __init__(self, *, reader: PromptReader) -> None:
        self._reader = reader

    async def execute(self, request: ListMyPromptsRequest) -> list[PromptSummary]:
        return await self._reader.list_submitted_by(request.actor_id)
