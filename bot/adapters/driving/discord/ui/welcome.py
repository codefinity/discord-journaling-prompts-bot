"""The welcome: a line in a journaling channel's chat for a member who joins its call, with a button to a private guide.

Discord shows a message to one member alone (an ephemeral message) only in
reply to that member's own command or click, and joining a voice channel is
neither. So the bot posts a short public line in the channel's chat that
mentions the member, with a How to journal button. The click is an
interaction, so the guide it shows is private ("Only you can see this"). The
line deletes itself after WELCOME_LIFETIME seconds.

A member is welcomed at most once per server every WELCOME_COOLDOWN seconds:
members join and leave calls often, and a dropped connection rejoins by
itself. The journaling channels of a server share its prompts, so one welcome
covers them all. The bot remembers when it welcomed each member in memory
only: a restart forgets it.

No use case is involved and nothing is stored: the guide is the same for
everyone, and a member in the call can see the channel. Anyone who clicks the
button gets the guide. The button is a DynamicItem, registered in setup_hook,
so it works after a restart; this module sends it and handles it.
"""

import logging
import re
import time
from collections.abc import Callable
from typing import Any, Self

import discord

from bot.adapters.driving.discord.ui.messages import report_failure
from bot.adapters.driving.discord.ui.review import missing_permissions

log = logging.getLogger(__name__)

WELCOME_COOLDOWN = 24 * 60 * 60  # seconds before the same member is welcomed again in the same server
WELCOME_LIFETIME = 5 * 60  # seconds before the bot deletes the welcome line
FORGET_AFTER = 10_000  # entries remembered before the expired ones are dropped
GUIDE_EMOJI = "\N{OPEN BOOK}"
GUIDE_TITLE = "\N{WRITING HAND} How to use journaling prompts"

# To post the welcome line in a journaling channel's chat. It has no embed, so
# it needs no Embed Links; the guide is a reply to the click, which needs none.
WELCOME_PERMISSIONS = {
    "view_channel": "View Channels",
    "send_messages": "Send Messages",
}


# --- The welcome line, and the guide behind its button -------------------------------


def welcome_line(member_mention: str) -> str:
    return f"Welcome, {member_mention}! Click below to see how to get a journaling prompt here."


def welcome_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(GuideButton())
    return view


def guide_embed() -> discord.Embed:
    embed = discord.Embed(
        title=GUIDE_TITLE,
        description="\n".join(
            [
                "1. Type `/journalingprompt` in this chat. The bot posts a prompt, chosen at random from the "
                "server's prompts, for everyone in the channel to write about.",
                "2. Click **Like** or **Dislike** under the prompt. The card shows how many members liked it, "
                "never who.",
                "3. Type `/addjournalingprompt` to suggest a prompt of your own. An admin reviews it before "
                "members get it.",
            ]
        ),
        colour=discord.Colour.blurple(),
    )
    embed.set_footer(text="You don't have to be in the call to use these commands.")
    return embed


class GuideButton(discord.ui.DynamicItem[discord.ui.Button], template=r"journaling:guide"):
    """Shows the guide to the member who clicked, and to them alone."""

    def __init__(self) -> None:
        super().__init__(
            discord.ui.Button(
                label="How to journal",
                emoji=GUIDE_EMOJI,
                style=discord.ButtonStyle.primary,
                custom_id="journaling:guide",
            )
        )

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            await interaction.response.send_message(embed=guide_embed(), ephemeral=True)
        except Exception as error:
            await report_failure(interaction, error)


# --- Welcoming members who join -------------------------------------------------------


class WelcomeMessages:
    """Posts the welcome line for members who join a journaling channel, at most once a day per server each."""

    def __init__(
        self,
        journaling_channel_ids: frozenset[int],
        *,
        cooldown: float = WELCOME_COOLDOWN,
        lifetime: float = WELCOME_LIFETIME,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._journaling_channel_ids = journaling_channel_ids
        self.cooldown = cooldown
        self.lifetime = lifetime
        self._clock = clock
        self._welcomed_at: dict[tuple[int, int], float] = {}  # (server, member) -> when
        self._warned_channels: set[int] = set()  # channels whose missing permissions were logged

    async def member_moved(
        self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ) -> None:
        """Welcome the member if they have just joined a journaling channel, unless they were welcomed recently."""
        channel = after.channel
        if member.bot or channel is None or channel.id not in self._journaling_channel_ids:
            return  # A bot, a member leaving a call, or a channel the bot doesn't work in.
        if before.channel is not None and before.channel.id == channel.id:
            return  # Still in the same channel: they muted, deafened or started a stream.
        if not isinstance(channel, discord.VoiceChannel):
            return  # A stage channel listed by mistake; on_ready logs it.
        if not self.can_post(channel):
            return
        now = self._clock()
        key = (channel.guild.id, member.id)
        welcomed_at = self._welcomed_at.get(key)
        if welcomed_at is not None and now - welcomed_at < self.cooldown:
            return
        # Remembered before posting, so two updates at once post one welcome.
        self._remember(key, now)
        try:
            await channel.send(
                welcome_line(member.mention),
                view=welcome_view(),
                # Notify the member, and nobody else.
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=[member]),
                delete_after=self.lifetime,
            )
        except discord.Forbidden:
            # Kept as welcomed: trying at every join would only fail again.
            log.warning(
                "Discord refused to let the bot post the welcome line in journaling channel %s. "
                "Check the bot's permissions there.",
                channel.id,
            )
        except discord.HTTPException:
            self._welcomed_at.pop(key, None)  # Try again at their next join.
            log.warning(
                "Could not post the welcome line for member %s in journaling channel %s",
                member.id,
                channel.id,
                exc_info=True,
            )

    def can_post(self, channel: discord.VoiceChannel) -> bool:
        """Whether the bot may post the welcome line in the channel. Logs what it lacks, once per channel."""
        missing = missing_permissions(channel, WELCOME_PERMISSIONS)
        if missing and channel.id not in self._warned_channels:
            self._warned_channels.add(channel.id)
            log.warning(
                "The bot can't welcome members in journaling channel %r in %r: give it %s there "
                "(Edit Channel > Permissions)",
                channel.name,
                channel.guild.name,
                ", ".join(missing),
            )
        return not missing

    def _remember(self, key: tuple[int, int], now: float) -> None:
        if len(self._welcomed_at) >= FORGET_AFTER:
            self._welcomed_at = {k: t for k, t in self._welcomed_at.items() if now - t < self.cooldown}
        self._welcomed_at[key] = now
