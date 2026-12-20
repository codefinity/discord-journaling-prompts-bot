"""Features 7 and 8, and the API: a member submits a prompt for their server. It waits for an admin."""

from bot.core.domain.prompt import NewPrompt, clean_text
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.prompt_repository import PromptRepository
from bot.core.ports.driving.commands.curation import SubmitPromptRequest, SubmitPromptUseCase
from bot.core.use_cases.access import require_journaling_channel, require_viewer


class SubmitPrompt(SubmitPromptUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        prompts: PromptRepository,
        journaling_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._prompts = prompts
        self._journaling_channel_ids = journaling_channel_ids

    async def execute(self, request: SubmitPromptRequest) -> int:
        channel = await require_journaling_channel(
            self._platform, self._journaling_channel_ids, request.channel_id
        )
        # Only a member who can see a journaling channel may add to its server's prompts.
        await require_viewer(self._platform, channel, request.actor_id)
        return await self._prompts.add(
            NewPrompt(
                guild_id=channel.guild_id,
                channel_id=channel.channel_id,
                text=clean_text(request.text),
                submitted_by=request.actor_id,
            )
        )
