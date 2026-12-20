"""Features 1 to 3 and 6: a member uses /journalingprompt in a journaling channel, and gets a random prompt of its server."""

import random
from collections.abc import Callable, Sequence

from bot.core.domain.prompt import least_shown
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.prompt_repository import PromptRepository
from bot.core.ports.driven.prompt_showings import PromptShowings
from bot.core.ports.driving.commands.journaling import ShowPromptRequest, ShowPromptUseCase
from bot.core.use_cases.access import require_journaling_channel, require_viewer


class ShowPrompt(ShowPromptUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        prompts: PromptRepository,
        showings: PromptShowings,
        journaling_channel_ids: frozenset[int],
        choose: Callable[[Sequence[int]], int] = random.choice,
    ) -> None:
        self._platform = platform
        self._prompts = prompts
        self._showings = showings
        self._journaling_channel_ids = journaling_channel_ids
        # Tests pass a chooser that is not random.
        self._choose = choose

    async def execute(self, request: ShowPromptRequest) -> int | None:
        channel = await require_journaling_channel(
            self._platform, self._journaling_channel_ids, request.channel_id
        )
        await require_viewer(self._platform, channel, request.user_id)

        usages = await self._prompts.usage_in(guild_id=channel.guild_id, channel_id=channel.channel_id)
        candidates = least_shown(usages)
        if not candidates:
            return None  # The server has no approved prompt yet.
        prompt_id = self._choose(candidates)
        await self._showings.record(
            prompt_id=prompt_id, channel_id=channel.channel_id, requested_by=request.user_id
        )
        return prompt_id
