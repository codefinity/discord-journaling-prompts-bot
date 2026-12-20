"""The Discord adapter for ChatPlatform: what it tells the core about channels and members (no Discord)."""

import asyncio
from types import SimpleNamespace

import discord

from bot.adapters.driven.discord.chat_platform import DiscordChatPlatform
from bot.core.ports.driven.chat_platform import NO_ACCESS, ChannelInfo, ChannelKind, MemberAccess
from tests.discord_fakes import FakeTextChannel, FakeVoiceChannel, fake_guild, http_error

MEMBER = SimpleNamespace(id=100, guild_permissions=discord.Permissions(manage_guild=False))
MANAGER = SimpleNamespace(id=900, guild_permissions=discord.Permissions(manage_guild=True))


def platform_with(channels=(), members=(), guild_id=7):
    """A client whose one server holds the channels and members; members not listed are fetched and not found."""
    guild = fake_guild(guild_id, "Journalers")
    by_id = {channel.id: channel for channel in channels}
    for channel in channels:
        channel.guild = guild

    async def fetch_member(user_id):
        raise http_error(discord.NotFound, 404, "Unknown Member")

    guild.get_member = {member.id: member for member in members}.get
    guild.fetch_member = fetch_member
    guild.get_channel = by_id.get
    client = SimpleNamespace(get_channel=by_id.get, get_guild={guild_id: guild}.get)
    return DiscordChatPlatform(client)


def test_voice_channels_are_journaling_channels_and_text_channels_admin_channels():
    platform = platform_with(
        [FakeVoiceChannel(1, name="Quiet writing"), FakeTextChannel(2, name="prompt-review", everyone_can_view=False)]
    )

    assert asyncio.run(platform.get_channel(1)) == ChannelInfo(1, 7, "Quiet writing", ChannelKind.VOICE, True)
    assert asyncio.run(platform.get_channel(2)) == ChannelInfo(2, 7, "prompt-review", ChannelKind.TEXT, False)


def test_other_kinds_of_channels_count_as_none():
    client = SimpleNamespace(get_channel={3: SimpleNamespace(id=3)}.get)  # such as a stage channel or thread

    assert asyncio.run(DiscordChatPlatform(client).get_channel(3)) is None
    assert asyncio.run(DiscordChatPlatform(client).get_channel(4)) is None


def test_member_access_says_whether_a_member_sees_a_channel_and_manages_the_server():
    voice = FakeVoiceChannel(1, everyone_can_view=False, can_view=frozenset({MANAGER.id}))
    platform = platform_with([voice], members=[MEMBER, MANAGER])

    def access(user_id, channel_id=1):
        return asyncio.run(platform.member_access(guild_id=7, channel_id=channel_id, user_id=user_id))

    assert access(MEMBER.id) == MemberAccess(can_view_channel=False, can_manage_server=False)
    assert access(MANAGER.id) == MemberAccess(can_view_channel=True, can_manage_server=True)
    assert access(MANAGER.id, channel_id=None) == MemberAccess(can_view_channel=False, can_manage_server=True)


def test_a_user_outside_the_server_or_a_server_the_bot_is_not_in_gets_no_access():
    platform = platform_with([FakeVoiceChannel(1)], members=[MEMBER])

    assert asyncio.run(platform.member_access(guild_id=7, channel_id=1, user_id=999)) == NO_ACCESS
    assert asyncio.run(platform.member_access(guild_id=8, channel_id=1, user_id=MEMBER.id)) == NO_ACCESS
