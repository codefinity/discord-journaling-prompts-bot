"""The welcome: a line in a journaling channel's chat, with a button to a private guide (no Discord)."""

import asyncio
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driving.discord.client import JournalingClient
from bot.adapters.driving.discord.ui.welcome import (
    FORGET_AFTER,
    GUIDE_TITLE,
    WELCOME_COOLDOWN,
    WELCOME_LIFETIME,
    GuideButton,
    WelcomeMessages,
    guide_embed,
    welcome_line,
)
from tests.discord_fakes import FakeClient, FakeInteraction, FakeVoiceChannel, fake_guild, http_error
from tests.fakes import (
    ADMIN_CHANNEL_IDS,
    CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    JOURNALING_CHANNEL_IDS,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_GUILD_ID,
    OTHER_MEMBER_ID,
    PLAIN_VOICE_CHANNEL_ID,
)


class FakeStageChannel(discord.StageChannel):
    def __init__(self, channel_id: int) -> None:  # without super().__init__, which needs Discord's data
        self.id = channel_id
        self.name = "Stage"
        self.guild = fake_guild()


class FakeMember:
    def __init__(self, member_id: int = MEMBER_ID, *, bot: bool = False) -> None:
        self.id = member_id
        self.bot = bot
        self.mention = f"<@{member_id}>"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def state(channel=None) -> SimpleNamespace:
    """A member's voice state: the voice channel they are in, or None."""
    return SimpleNamespace(channel=channel)


@pytest.fixture
def channels():
    guild = fake_guild()
    return SimpleNamespace(
        journaling=FakeVoiceChannel(CHANNEL_ID, name="Quiet writing", guild=guild),
        other_journaling=FakeVoiceChannel(OTHER_CHANNEL_ID, name="Morning pages", guild=guild),
        elsewhere=FakeVoiceChannel(ELSEWHERE_CHANNEL_ID, guild=fake_guild(OTHER_GUILD_ID, "Elsewhere")),
        plain_voice=FakeVoiceChannel(PLAIN_VOICE_CHANNEL_ID, name="Gaming", guild=guild),
    )


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def welcomes(clock):
    return WelcomeMessages(JOURNALING_CHANNEL_IDS, clock=clock)


def move(welcomes, member, before=None, after=None):
    asyncio.run(welcomes.member_moved(member, state(before), state(after)))


def test_a_member_who_joins_a_journaling_channel_is_welcomed_in_its_chat(welcomes, channels):
    member = FakeMember()
    move(welcomes, member, after=channels.journaling)
    [sent] = channels.journaling.sent
    assert sent.content == welcome_line(f"<@{MEMBER_ID}>")
    [button] = sent.view.children
    assert (button.item.label, button.custom_id) == ("How to journal", "journaling:guide")
    assert sent.delete_after == WELCOME_LIFETIME
    # It notifies the member, and nobody else.
    assert sent.allowed_mentions.users == [member]
    assert sent.allowed_mentions.everyone is False
    assert sent.allowed_mentions.roles is False


def test_the_button_shows_the_guide_to_the_member_who_clicked_alone():
    interaction = FakeInteraction(FakeClient(), OTHER_MEMBER_ID, channel_id=CHANNEL_ID)
    asyncio.run(GuideButton().callback(interaction))
    [(content, kwargs)] = interaction.response.sent
    assert content is None
    assert kwargs["ephemeral"] is True
    assert kwargs["embed"].title == GUIDE_TITLE


def test_the_guide_explains_both_commands_and_the_reactions():
    guide = guide_embed().description
    assert "`/journalingprompt`" in guide
    assert "**Like** or **Dislike**" in guide
    assert "`/addjournalingprompt`" in guide


def test_moving_into_a_journaling_channel_from_another_voice_channel_counts_as_joining(welcomes, channels):
    move(welcomes, FakeMember(), before=channels.plain_voice, after=channels.journaling)
    assert len(channels.journaling.sent) == 1


@pytest.mark.parametrize(
    "before, after",
    [
        ("journaling", "journaling"),  # muted, deafened or started a stream
        ("journaling", None),  # left the call
        (None, "plain_voice"),  # joined a voice channel the bot doesn't work in
        ("journaling", "plain_voice"),  # moved out of a journaling channel
    ],
)
def test_nothing_is_posted_unless_the_member_has_just_joined_a_journaling_channel(welcomes, channels, before, after):
    move(
        welcomes,
        FakeMember(),
        before=getattr(channels, before) if before else None,
        after=getattr(channels, after) if after else None,
    )
    assert channels.journaling.sent == channels.plain_voice.sent == []


def test_bots_are_not_welcomed(welcomes, channels):
    move(welcomes, FakeMember(bot=True), after=channels.journaling)
    assert channels.journaling.sent == []


def test_a_stage_channel_listed_by_mistake_gets_no_welcome(clock):
    stage = FakeStageChannel(77)
    stage.send = None  # Fails the test if called.
    move(WelcomeMessages(frozenset({77}), clock=clock), FakeMember(), after=stage)


def test_a_member_is_welcomed_at_most_once_a_day_in_a_server(welcomes, channels, clock):
    member = FakeMember()
    move(welcomes, member, after=channels.journaling)
    move(welcomes, member, before=channels.journaling)
    clock.now += WELCOME_COOLDOWN - 1
    move(welcomes, member, after=channels.journaling)
    move(welcomes, member, after=channels.other_journaling)  # another journaling channel of the same server
    assert len(channels.journaling.sent) == 1
    assert channels.other_journaling.sent == []

    clock.now += 1
    move(welcomes, member, after=channels.other_journaling)
    assert len(channels.other_journaling.sent) == 1


def test_each_server_and_each_member_is_counted_apart(welcomes, channels):
    member, other = FakeMember(), FakeMember(OTHER_MEMBER_ID)
    move(welcomes, member, after=channels.journaling)
    move(welcomes, member, after=channels.elsewhere)
    move(welcomes, other, after=channels.journaling)
    assert [sent.content for sent in channels.journaling.sent] == [
        welcome_line(f"<@{MEMBER_ID}>"),
        welcome_line(f"<@{OTHER_MEMBER_ID}>"),
    ]
    assert len(channels.elsewhere.sent) == 1


def test_without_permission_to_post_the_bot_says_what_it_lacks_once_and_welcomes_later(welcomes, channels, caplog):
    channel = channels.journaling
    channel.granted = ("view_channel",)
    move(welcomes, FakeMember(), after=channel)
    move(welcomes, FakeMember(OTHER_MEMBER_ID), after=channel)
    assert channel.sent == []
    assert caplog.text.count("The bot can't welcome members in journaling channel 'Quiet writing'") == 1
    assert "give it Send Messages there" in caplog.text

    channel.granted = ("view_channel", "send_messages")
    move(welcomes, FakeMember(), after=channel)
    assert len(channel.sent) == 1


def test_a_refused_post_is_logged_and_not_tried_again_that_day(welcomes, channels, caplog):
    channel = channels.journaling
    channel.fail_with = http_error(discord.Forbidden, 403, "Missing Access")
    move(welcomes, FakeMember(), after=channel)
    assert f"Discord refused to let the bot post the welcome line in journaling channel {CHANNEL_ID}" in caplog.text

    channel.fail_with = None
    move(welcomes, FakeMember(), after=channel)
    assert channel.sent == []


def test_another_failure_is_logged_and_tried_again_at_the_next_join(welcomes, channels, caplog):
    channel = channels.journaling
    channel.fail_with = http_error(discord.HTTPException, 500, "Internal Server Error")
    move(welcomes, FakeMember(), after=channel)
    assert f"Could not post the welcome line for member {MEMBER_ID}" in caplog.text

    channel.fail_with = None
    move(welcomes, FakeMember(), after=channel)
    assert len(channel.sent) == 1


def test_expired_entries_are_forgotten_once_there_are_many(clock, channels):
    welcomes = WelcomeMessages(JOURNALING_CHANNEL_IDS, clock=clock)

    async def join_all():  # on one event loop: an asyncio.run each would take seconds
        for member_id in range(FORGET_AFTER):
            await welcomes.member_moved(FakeMember(member_id), state(None), state(channels.journaling))

    asyncio.run(join_all())
    clock.now += WELCOME_COOLDOWN
    move(welcomes, FakeMember(FORGET_AFTER), after=channels.journaling)
    assert len(welcomes._welcomed_at) == 1


def test_the_client_asks_for_voice_states_and_welcomes_members_who_join(channels):
    client = JournalingClient(journaling_channel_ids=JOURNALING_CHANNEL_IDS, admin_channel_ids=ADMIN_CHANNEL_IDS)
    assert client.intents.voice_states
    assert client.intents.members
    assert not client.intents.message_content
    asyncio.run(client.on_voice_state_update(FakeMember(), state(None), state(channels.journaling)))
    assert len(channels.journaling.sent) == 1


def test_the_client_handles_clicks_on_the_guide_button_after_a_restart():
    client = JournalingClient(journaling_channel_ids=JOURNALING_CHANNEL_IDS, admin_channel_ids=ADMIN_CHANNEL_IDS)

    async def no_sync():  # Registering the commands needs Discord.
        return []

    client.tree.sync = no_sync
    asyncio.run(client.setup_hook())
    patterns = client._connection._view_store._dynamic_items
    assert any(pattern.fullmatch("journaling:guide") for pattern in patterns)
