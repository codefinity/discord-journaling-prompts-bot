"""Feature 8 and the API: an admin approves a pending prompt, so members start to get it, or rejects it."""

from bot.core.domain.errors import PromptNotFound, PromptNotPending
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.prompt_repository import PromptRepository
from bot.core.ports.driving.commands.curation import ReviewPromptRequest, ReviewPromptUseCase
from bot.core.use_cases.access import require_admin


class ReviewPrompt(ReviewPromptUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        prompts: PromptRepository,
        admin_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._prompts = prompts
        self._admin_channel_ids = admin_channel_ids

    async def execute(self, request: ReviewPromptRequest) -> None:
        prompt = await self._prompts.get(request.prompt_id)
        if prompt is None:
            raise PromptNotFound
        # The prompt's own server decides, even if the channel it came from has since gone.
        await require_admin(
            self._platform, self._admin_channel_ids, guild_id=prompt.guild_id, user_id=request.actor_id
        )
        reviewed = prompt.review(request.verdict, request.actor_id)  # PromptNotPending
        if not await self._prompts.save_review(reviewed):
            # Another admin reviewed it in the meantime; their review stands.
            current = await self._prompts.get(request.prompt_id)
            raise PromptNotPending(current.status if current is not None else reviewed.status)
