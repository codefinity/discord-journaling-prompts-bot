"""Fake driven ports, for testing use cases without Discord or a database."""

from collections.abc import Callable
from datetime import UTC, datetime

from bot.core.domain.prompt import NewPrompt, Prompt, PromptStatus, PromptUsage, Reaction
from bot.core.ports.driven.chat_platform import NO_ACCESS, ChannelInfo, ChannelKind, ChatPlatform, MemberAccess
from bot.core.ports.driven.prompt_reactions import PromptReactions
from bot.core.ports.driven.prompt_reader import PromptReader
from bot.core.ports.driven.prompt_repository import PromptRepository
from bot.core.ports.driven.prompt_showings import PromptShowings
from bot.core.ports.driving.queries.curation import PromptSummary
from bot.core.ports.driving.queries.journaling import PromptCard

VOICE, TEXT = ChannelKind.VOICE, ChannelKind.TEXT

GUILD_ID = 1
OTHER_GUILD_ID = 2
CHANNEL_ID = 10  # a journaling voice channel everyone can see
OTHER_CHANNEL_ID = 11  # another journaling voice channel in the same server
HIDDEN_CHANNEL_ID = 12  # a journaling voice channel MEMBER and OTHER_MEMBER cannot see
GONE_CHANNEL_ID = 13  # a journaling channel in .env that the bot cannot see (deleted)
TEXT_CHANNEL_ID = 14  # a text channel put in JOURNALING_CHANNEL_IDS by mistake
PLAIN_VOICE_CHANNEL_ID = 20  # a voice channel that is not a journaling channel
ELSEWHERE_CHANNEL_ID = 30  # a journaling voice channel in OTHER_GUILD
JOURNALING_CHANNEL_IDS = frozenset(
    {CHANNEL_ID, OTHER_CHANNEL_ID, HIDDEN_CHANNEL_ID, GONE_CHANNEL_ID, TEXT_CHANNEL_ID, ELSEWHERE_CHANNEL_ID}
)
ADMIN_CHANNEL_ID = 40  # GUILD's admin channel: only ADMIN (and the bot) can see it
ELSEWHERE_ADMIN_CHANNEL_ID = 41  # OTHER_GUILD's admin channel: only OTHER_ADMIN can see it
ADMIN_CHANNEL_IDS = frozenset({ADMIN_CHANNEL_ID, ELSEWHERE_ADMIN_CHANNEL_ID})

MEMBER_ID = 100
OTHER_MEMBER_ID = 101
ADMIN_ID = 500  # can see GUILD's admin channel, without Manage Server
OTHER_ADMIN_ID = 501  # can see OTHER_GUILD's admin channel only
MANAGER_ID = 900  # has Manage Server in GUILD
STRANGER_ID = 999  # in no server the bot is in

SUBMITTED_AT = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
REVIEWED_AT = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)


class FakeChatPlatform(ChatPlatform):
    """Discord as a few collections: the channels the bot sees, who is in each server, and who sees what."""

    def __init__(self) -> None:
        self.channels: dict[int, ChannelInfo] = {
            CHANNEL_ID: ChannelInfo(CHANNEL_ID, GUILD_ID, "Quiet writing", VOICE, everyone_can_view=True),
            OTHER_CHANNEL_ID: ChannelInfo(OTHER_CHANNEL_ID, GUILD_ID, "evening pages", VOICE, everyone_can_view=True),
            HIDDEN_CHANNEL_ID: ChannelInfo(HIDDEN_CHANNEL_ID, GUILD_ID, "staff journal", VOICE, everyone_can_view=False),
            TEXT_CHANNEL_ID: ChannelInfo(TEXT_CHANNEL_ID, GUILD_ID, "general", TEXT, everyone_can_view=True),
            PLAIN_VOICE_CHANNEL_ID: ChannelInfo(PLAIN_VOICE_CHANNEL_ID, GUILD_ID, "gaming", VOICE, everyone_can_view=True),
            ELSEWHERE_CHANNEL_ID: ChannelInfo(ELSEWHERE_CHANNEL_ID, OTHER_GUILD_ID, "Morning pages", VOICE, everyone_can_view=True),
            ADMIN_CHANNEL_ID: ChannelInfo(ADMIN_CHANNEL_ID, GUILD_ID, "prompt-review", TEXT, everyone_can_view=False),
            ELSEWHERE_ADMIN_CHANNEL_ID: ChannelInfo(
                ELSEWHERE_ADMIN_CHANNEL_ID, OTHER_GUILD_ID, "admins", TEXT, everyone_can_view=False
            ),
        }
        self.members: dict[int, set[int]] = {  # server ID -> its members
            GUILD_ID: {MEMBER_ID, OTHER_MEMBER_ID, ADMIN_ID, MANAGER_ID},
            OTHER_GUILD_ID: {MEMBER_ID, OTHER_ADMIN_ID},
        }
        self.hidden_from: dict[int, set[int]] = {  # channel ID -> members who cannot see it
            HIDDEN_CHANNEL_ID: {MEMBER_ID, OTHER_MEMBER_ID},
        }
        self.only_for: dict[int, set[int]] = {  # channel ID -> the only members who can see it
            ADMIN_CHANNEL_ID: {ADMIN_ID},
            ELSEWHERE_ADMIN_CHANNEL_ID: {OTHER_ADMIN_ID},
        }
        self.server_managers: set[tuple[int, int]] = {(GUILD_ID, MANAGER_ID)}

    async def get_channel(self, channel_id):
        return self.channels.get(channel_id)

    async def member_access(self, *, guild_id, channel_id, user_id):
        if user_id not in self.members.get(guild_id, set()):
            return NO_ACCESS
        channel = self.channels.get(channel_id) if channel_id is not None else None
        return MemberAccess(
            can_view_channel=(
                channel is not None
                and channel.guild_id == guild_id
                and user_id not in self.hidden_from.get(channel.channel_id, set())
                and user_id in self.only_for.get(channel.channel_id, {user_id})
            ),
            can_manage_server=(guild_id, user_id) in self.server_managers,
        )


class FakeStore(PromptRepository, PromptShowings, PromptReactions, PromptReader):
    """The database as dictionaries, behind both the write side's ports and the read side's."""

    def __init__(self) -> None:
        self.prompts: dict[int, Prompt] = {}
        self.showings: list[tuple[int, int, int]] = []  # (prompt ID, channel ID, requested by), oldest first
        self.reactions: dict[tuple[int, int], Reaction] = {}  # (user ID, prompt ID) -> reaction
        # Lets a test act just before a review is saved, as another request would.
        self.before_save_review: Callable[[Prompt], None] = lambda prompt: None
        self._last_id = 0

    # --- Write side ---

    async def add(self, prompt: NewPrompt) -> int:
        self._last_id += 1
        self.prompts[self._last_id] = Prompt(
            prompt_id=self._last_id,
            guild_id=prompt.guild_id,
            channel_id=prompt.channel_id,
            text=prompt.text,
            submitted_by=prompt.submitted_by,
            status=PromptStatus.PENDING,
            reviewed_by=None,
        )
        return self._last_id

    async def get(self, prompt_id):
        return self.prompts.get(prompt_id)

    async def save_review(self, prompt):
        self.before_save_review(prompt)
        if self.prompts[prompt.prompt_id].status is not PromptStatus.PENDING:
            return False
        self.prompts[prompt.prompt_id] = prompt
        return True

    async def usage_in(self, *, guild_id, channel_id):
        return [
            PromptUsage(
                prompt_id=prompt_id,
                times_shown=sum(1 for p, c, _ in self.showings if p == prompt_id and c == channel_id),
            )
            for prompt_id, prompt in sorted(self.prompts.items())
            if prompt.guild_id == guild_id and prompt.status is PromptStatus.APPROVED
        ]

    async def record(self, *, prompt_id, channel_id, requested_by):
        assert prompt_id in self.prompts, "the database refuses showings of prompts that don't exist"
        self.showings.append((prompt_id, channel_id, requested_by))

    async def was_shown_in(self, *, prompt_id, channel_id):
        return any(p == prompt_id and c == channel_id for p, c, _ in self.showings)

    async def record_reaction(self, *, user_id, prompt_id, reaction):
        assert prompt_id in self.prompts, "the database refuses reactions to prompts that don't exist"
        self.reactions[(user_id, prompt_id)] = reaction

    # --- Read side ---

    async def get_card(self, prompt_id):
        prompt = self.prompts.get(prompt_id)
        if prompt is None or prompt.status is not PromptStatus.APPROVED:
            return None
        likes, dislikes = self._counts(prompt_id)
        return PromptCard(
            prompt_id=prompt_id,
            guild_id=prompt.guild_id,
            text=prompt.text,
            submitted_by=prompt.submitted_by,
            likes=likes,
            dislikes=dislikes,
        )

    async def get_summary(self, prompt_id):
        prompt = self.prompts.get(prompt_id)
        return self._summary(prompt) if prompt is not None else None

    async def list_for_guild(self, guild_id, status=None):
        return [
            self._summary(prompt)
            for _, prompt in sorted(self.prompts.items())
            if prompt.guild_id == guild_id and (status is None or prompt.status is status)
        ]

    async def list_submitted_by(self, user_id):
        return [self._summary(prompt) for _, prompt in sorted(self.prompts.items()) if prompt.submitted_by == user_id]

    def _counts(self, prompt_id: int) -> tuple[int, int]:
        reactions = [r for (_, p), r in self.reactions.items() if p == prompt_id]
        return reactions.count(Reaction.LIKE), reactions.count(Reaction.DISLIKE)

    def _summary(self, prompt: Prompt) -> PromptSummary:
        likes, dislikes = self._counts(prompt.prompt_id)
        return PromptSummary(
            prompt_id=prompt.prompt_id,
            guild_id=prompt.guild_id,
            channel_id=prompt.channel_id,
            text=prompt.text,
            status=prompt.status,
            submitted_by=prompt.submitted_by,
            submitted_at=SUBMITTED_AT,
            reviewed_by=prompt.reviewed_by,
            reviewed_at=REVIEWED_AT if prompt.reviewed_by is not None else None,
            times_shown=sum(1 for p, _, _ in self.showings if p == prompt.prompt_id),
            likes=likes,
            dislikes=dislikes,
        )


def add_prompt(
    store: FakeStore,
    *,
    status: PromptStatus = PromptStatus.APPROVED,
    text: str = "What are you grateful for today?",
    submitted_by: int = OTHER_MEMBER_ID,
    guild_id: int = GUILD_ID,
    channel_id: int = CHANNEL_ID,
) -> int:
    """Put a prompt in the store, approved by MANAGER unless a status says otherwise, and return its ID."""
    store._last_id += 1
    prompt_id = store._last_id
    store.prompts[prompt_id] = Prompt(
        prompt_id=prompt_id,
        guild_id=guild_id,
        channel_id=channel_id,
        text=text,
        submitted_by=submitted_by,
        status=status,
        reviewed_by=None if status is PromptStatus.PENDING else MANAGER_ID,
    )
    return prompt_id
