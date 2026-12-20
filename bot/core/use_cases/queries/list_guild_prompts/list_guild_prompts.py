"""API: an admin lists a server's prompts, for example the ones waiting for review."""

from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.prompt_reader import PromptReader
from bot.core.ports.driving.queries.curation import (
    ListGuildPromptsRequest,
    ListGuildPromptsUseCase,
    PromptSummary,
)
from bot.core.use_cases.access import require_admin


class ListGuildPrompts(ListGuildPromptsUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        reader: PromptReader,
        admin_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._reader = reader
        self._admin_channel_ids = admin_channel_ids

    async def execute(self, request: ListGuildPromptsRequest) -> list[PromptSummary]:
        # The same rule as ReviewPrompt: whoever may review a server's prompts may list them.
        await require_admin(
            self._platform, self._admin_channel_ids, guild_id=request.guild_id, user_id=request.actor_id
        )
        return await self._reader.list_for_guild(request.guild_id, request.status)
