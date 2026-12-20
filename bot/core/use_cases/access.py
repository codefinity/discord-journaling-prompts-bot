"""Checks shared by the use cases: which channels the bot works in, and who may use or review prompts.

Every check asks Discord through ChatPlatform when it runs, because Discord
owns servers, channels and permissions. The checks live here, in the core,
and not in the driving adapters: a button or an API route alone proves nothing.
"""

from bot.core.domain.errors import CannotViewChannel, NotAJournalingChannel, NotAnAdmin
from bot.core.ports.driven.chat_platform import ChannelInfo, ChannelKind, ChatPlatform


async def admin_channel(
    platform: ChatPlatform, admin_channel_ids: frozenset[int], guild_id: int
) -> ChannelInfo | None:
    """Return the server's admin channel, or None if it has none.

    That is the first, by ID, of the channels in ADMIN_CHANNEL_IDS that is a
    text channel in the server, that the bot can see, and that @everyone
    cannot see. An admin channel every member can see is ignored: otherwise a
    mistake in its permissions would let every member approve prompts.
    """
    for channel_id in sorted(admin_channel_ids):
        channel = await platform.get_channel(channel_id)
        if (
            channel is not None
            and channel.kind is ChannelKind.TEXT
            and channel.guild_id == guild_id
            and not channel.everyone_can_view
        ):
            return channel
    return None


async def is_admin(
    platform: ChatPlatform, admin_channel_ids: frozenset[int], *, guild_id: int, user_id: int
) -> bool:
    """Whether the user may review the server's prompts (the user's "admin").

    Admins are the members who can see the server's admin channel, where the
    review cards are, and the members with the Manage Server permission.
    """
    admins = await admin_channel(platform, admin_channel_ids, guild_id)
    access = await platform.member_access(
        guild_id=guild_id,
        channel_id=admins.channel_id if admins is not None else None,
        user_id=user_id,
    )
    return access.can_manage_server or (admins is not None and access.can_view_channel)


async def require_journaling_channel(
    platform: ChatPlatform, journaling_channel_ids: frozenset[int], channel_id: int
) -> ChannelInfo:
    """Return the channel if it is a journaling voice channel the bot can see, or raise NotAJournalingChannel."""
    if channel_id not in journaling_channel_ids:
        raise NotAJournalingChannel
    channel = await platform.get_channel(channel_id)
    if channel is None or channel.kind is not ChannelKind.VOICE:
        raise NotAJournalingChannel
    return channel


async def require_viewer(platform: ChatPlatform, channel: ChannelInfo, user_id: int) -> None:
    """Raise CannotViewChannel unless the user is in the channel's server and can see it."""
    access = await platform.member_access(
        guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=user_id
    )
    if not access.can_view_channel:
        raise CannotViewChannel


async def require_admin(
    platform: ChatPlatform, admin_channel_ids: frozenset[int], *, guild_id: int, user_id: int
) -> None:
    """Raise NotAnAdmin unless the user may review the server's prompts (see is_admin)."""
    if not await is_admin(platform, admin_channel_ids, guild_id=guild_id, user_id=user_id):
        raise NotAnAdmin
