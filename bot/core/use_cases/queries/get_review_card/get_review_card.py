"""Feature 8: the review card, a submitted prompt as admins see it, and the admin channel it goes to."""

from bot.core.domain.errors import PromptNotFound
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.prompt_reader import PromptReader
from bot.core.ports.driving.queries.curation import GetReviewCardRequest, GetReviewCardUseCase, ReviewCard
from bot.core.use_cases.access import admin_channel, is_admin


class GetReviewCard(GetReviewCardUseCase):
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

    async def execute(self, request: GetReviewCardRequest) -> ReviewCard:
        prompt = await self._reader.get_summary(request.prompt_id)
        if prompt is None:
            raise PromptNotFound
        # The submitter, to post the card, or an admin, to redraw it after a
        # review. Anyone else need not know the prompt exists.
        if request.actor_id != prompt.submitted_by and not await is_admin(
            self._platform, self._admin_channel_ids, guild_id=prompt.guild_id, user_id=request.actor_id
        ):
            raise PromptNotFound
        admins = await admin_channel(self._platform, self._admin_channel_ids, prompt.guild_id)
        return ReviewCard(prompt=prompt, admin_channel_id=admins.channel_id if admins is not None else None)
