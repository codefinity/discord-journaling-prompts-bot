"""Features 4 and 5: a member likes or dislikes a prompt posted in a journaling channel they can see."""

from bot.core.domain.errors import PromptNotShown
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.prompt_reactions import PromptReactions
from bot.core.ports.driven.prompt_showings import PromptShowings
from bot.core.ports.driving.commands.journaling import ReactToPromptRequest, ReactToPromptUseCase
from bot.core.use_cases.access import require_journaling_channel, require_viewer


class ReactToPrompt(ReactToPromptUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        showings: PromptShowings,
        reactions: PromptReactions,
        journaling_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._showings = showings
        self._reactions = reactions
        self._journaling_channel_ids = journaling_channel_ids

    async def execute(self, request: ReactToPromptRequest) -> None:
        channel = await require_journaling_channel(
            self._platform, self._journaling_channel_ids, request.channel_id
        )
        await require_viewer(self._platform, channel, request.user_id)
        # Members react from the prompt's card, which is in the channel it was
        # posted in. A prompt never posted there (or that doesn't exist) is refused.
        if not await self._showings.was_shown_in(prompt_id=request.prompt_id, channel_id=channel.channel_id):
            raise PromptNotShown
        await self._reactions.record_reaction(
            user_id=request.user_id, prompt_id=request.prompt_id, reaction=request.reaction
        )
