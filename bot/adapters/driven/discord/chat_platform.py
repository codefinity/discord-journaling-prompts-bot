"""Answers the core's questions about Discord with discord.py (driven adapter for the ChatPlatform port).

It is kept apart from the event handlers in adapters/driving/discord/, even
though both use discord.py.
"""

import discord

from bot.core.ports.driven.chat_platform import NO_ACCESS, ChannelInfo, ChannelKind, ChatPlatform, MemberAccess


class DiscordChatPlatform(ChatPlatform):
    def __init__(self, client: discord.Client) -> None:
        self._client = client

    async def get_channel(self, channel_id: int) -> ChannelInfo | None:
        channel = self._client.get_channel(channel_id)
        kind = _kind_of(channel)
        if kind is None:
            return None
        assert isinstance(channel, (discord.TextChannel, discord.VoiceChannel))
        return ChannelInfo(
            channel_id=channel.id,
            guild_id=channel.guild.id,
            name=channel.name,
            kind=kind,
            # The @everyone role's permissions, with the channel's overwrites.
            everyone_can_view=channel.permissions_for(channel.guild.default_role).view_channel,
        )

    async def member_access(self, *, guild_id: int, channel_id: int | None, user_id: int) -> MemberAccess:
        guild = self._client.get_guild(guild_id)
        if guild is None:
            return NO_ACCESS
        member = await _get_member(guild, user_id)
        if member is None:
            return NO_ACCESS
        channel = guild.get_channel(channel_id) if channel_id is not None else None
        return MemberAccess(
            can_view_channel=(
                isinstance(channel, (discord.TextChannel, discord.VoiceChannel))
                and channel.permissions_for(member).view_channel
            ),
            # guild_permissions grants everything to the owner and to Administrators.
            can_manage_server=member.guild_permissions.manage_guild,
        )


def _kind_of(channel: object) -> ChannelKind | None:
    """Voice channels are the journaling channels, text channels (announcement ones too) the admin channels.

    Stage channels, threads, forums and categories are neither.
    """
    if isinstance(channel, discord.VoiceChannel):
        return ChannelKind.VOICE
    if isinstance(channel, discord.TextChannel):
        return ChannelKind.TEXT
    return None


async def _get_member(guild: discord.Guild, user_id: int) -> discord.Member | None:
    """Return the member from the cache, or ask Discord. None if they are not in the server."""
    # With the Server Members intent, the cache holds every member once the
    # bot is ready. Asking Discord covers the moments before that.
    member = guild.get_member(user_id)
    if member is not None:
        return member
    try:
        return await guild.fetch_member(user_id)
    except discord.NotFound:
        return None
