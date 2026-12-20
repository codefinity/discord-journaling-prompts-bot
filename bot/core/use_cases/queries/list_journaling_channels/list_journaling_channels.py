"""Feature 6 and the API: the journaling voice channels a member can use, and so submit prompts from."""

from bot.core.ports.driven.chat_platform import ChannelKind, ChatPlatform
from bot.core.ports.driving.queries.journaling import (
    JournalingChannel,
    ListJournalingChannelsRequest,
    ListJournalingChannelsUseCase,
)


class ListJournalingChannels(ListJournalingChannelsUseCase):
    def __init__(self, *, platform: ChatPlatform, journaling_channel_ids: frozenset[int]) -> None:
        self._platform = platform
        self._journaling_channel_ids = journaling_channel_ids

    async def execute(self, request: ListJournalingChannelsRequest) -> list[JournalingChannel]:
        channels = []
        for channel_id in self._journaling_channel_ids:
            channel = await self._platform.get_channel(channel_id)
            if channel is None or channel.kind is not ChannelKind.VOICE:
                continue  # Deleted, or the bot cannot see it: the client logs it at start-up.
            if request.guild_id is not None and channel.guild_id != request.guild_id:
                continue
            access = await self._platform.member_access(
                guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=request.user_id
            )
            if access.can_view_channel:
                channels.append(
                    JournalingChannel(channel_id=channel.channel_id, guild_id=channel.guild_id, name=channel.name)
                )
        channels.sort(key=lambda channel: (channel.name.casefold(), channel.channel_id))
        return channels
