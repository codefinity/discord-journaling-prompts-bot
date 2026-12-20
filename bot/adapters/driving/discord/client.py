"""The Discord client: receives events and interactions from Discord and hands them to the core (driving adapter)."""

import logging

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.add_prompt import CardButton, SentDrafts, add_prompt_command
from bot.adapters.driving.discord.ui.messages import report_failure
from bot.adapters.driving.discord.ui.prompt import ReactionButton, journaling_prompt_command
from bot.adapters.driving.discord.ui.review import ReviewButton, check_admin_channels
from bot.adapters.driving.discord.ui.welcome import GuideButton, WelcomeMessages
from bot.adapters.driving.discord.use_cases import DiscordUseCases

log = logging.getLogger(__name__)


class JournalingClient(discord.Client):
    def __init__(self, *, journaling_channel_ids: frozenset[int], admin_channel_ids: frozenset[int]) -> None:
        intents = discord.Intents.none()
        intents.guilds = True  # servers and their channels
        # Privileged (turned on in the Developer Portal): every member's
        # roles, to check what they can see and whether they are an admin.
        intents.members = True
        # Members joining and leaving voice channels, for the welcome line
        # (ui/welcome.py). Not privileged.
        intents.voice_states = True
        # The bot uses only the voice channels' chat and never joins a call,
        # so it needs no audio libraries; don't warn that they are missing.
        discord.VoiceClient.warn_nacl = False
        discord.VoiceClient.warn_dave = False
        super().__init__(intents=intents)
        # The voice channels whose chat /journalingprompt and /addjournalingprompt work in.
        self.journaling_channel_ids = journaling_channel_ids
        # Where each server's admins review suggested prompts (ui/review.py).
        self.admin_channel_ids = admin_channel_ids
        self.tree = app_commands.CommandTree(self)
        self.tree.add_command(journaling_prompt_command)
        self.tree.add_command(add_prompt_command)
        self.tree.error(self._on_app_command_error)
        # The /addjournalingprompt cards already submitted, so a second click doesn't submit them again.
        self.sent_drafts = SentDrafts()
        # The welcome line, with a button to a private guide, for members who join a journaling channel.
        self.welcomes = WelcomeMessages(journaling_channel_ids)
        self._use_cases: DiscordUseCases | None = None

    # The use cases need a ChatPlatform, which needs this client, so main.py
    # sets them after creating the client instead of passing them in.
    @property
    def use_cases(self) -> DiscordUseCases:
        if self._use_cases is None:
            raise RuntimeError("main.py must set use_cases before the bot starts")
        return self._use_cases

    @use_cases.setter
    def use_cases(self, use_cases: DiscordUseCases) -> None:
        self._use_cases = use_cases

    async def setup_hook(self) -> None:
        # Handle clicks on every button (Like, Dislike, the /addjournalingprompt
        # card's, Approve and Reject, How to journal), including those sent
        # before a restart.
        self.add_dynamic_items(ReactionButton, CardButton, ReviewButton, GuideButton)
        # Register /journalingprompt and /addjournalingprompt with Discord. It
        # replaces the bot's global commands with the ones in the tree, so it
        # is safe to run on every start.
        await self.tree.sync()

    async def on_ready(self) -> None:
        # Also called after Discord drops the connection and the bot reconnects.
        for channel_id in sorted(self.journaling_channel_ids):
            channel = self.get_channel(channel_id)
            if isinstance(channel, discord.VoiceChannel):
                log.info("Serving journaling channel %r in %r", channel.name, channel.guild.name)
                self.welcomes.can_post(channel)  # Logs the permissions it lacks to welcome members.
            else:
                log.error(
                    "Journaling channel %s in JOURNALING_CHANNEL_IDS is not a voice channel the bot can see",
                    channel_id,
                )
        # Where the review cards of suggested prompts go.
        check_admin_channels(self)

    async def on_voice_state_update(
        self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ) -> None:
        # A member joined, left or moved between voice channels, or muted themselves.
        await self.welcomes.member_moved(member, before, after)

    async def _on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        original = error.original if isinstance(error, app_commands.CommandInvokeError) else error
        await report_failure(interaction, original)
