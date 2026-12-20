"""The journaling prompt, and the rules for its text and its review."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from bot.core.domain.errors import InvalidPromptText, PromptNotPending

# A prompt is shown as a Discord embed's description, which allows 4096
# characters. A journaling prompt is a question or a short paragraph, so 1000
# keeps every card readable at a glance.
TEXT_MAX_LENGTH = 1000


class PromptStatus(StrEnum):
    """Where a prompt is in its review. Only approved prompts are shown to members."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Reaction(StrEnum):
    """What a member thought of a prompt."""

    LIKE = "like"
    DISLIKE = "dislike"


class Verdict(StrEnum):
    """An admin's decision about a pending prompt."""

    APPROVE = "approve"
    REJECT = "reject"


@dataclass(frozen=True)
class NewPrompt:
    """A prompt as submitted, before the repository gives it an ID. It starts pending."""

    guild_id: int
    """The server whose members are shown it, once approved."""
    channel_id: int
    """The journaling channel it was submitted from."""
    text: str
    submitted_by: int


@dataclass(frozen=True)
class Prompt:
    """A journaling prompt, shared by every journaling channel of its server."""

    prompt_id: int
    guild_id: int
    channel_id: int
    text: str
    submitted_by: int
    status: PromptStatus
    reviewed_by: int | None

    def review(self, verdict: Verdict, reviewer_id: int) -> Prompt:
        """Return the prompt approved or rejected by the reviewer, or raise PromptNotPending.

        A review is final: an approved prompt may already have been shown, and
        a rejected one is not offered again.
        """
        if self.status is not PromptStatus.PENDING:
            raise PromptNotPending(self.status)
        status = PromptStatus.APPROVED if verdict is Verdict.APPROVE else PromptStatus.REJECTED
        return replace(self, status=status, reviewed_by=reviewer_id)


@dataclass(frozen=True)
class PromptUsage:
    """An approved prompt, and how many times it has been shown in one channel."""

    prompt_id: int
    times_shown: int


def clean_text(raw: str) -> str:
    """Return the prompt without surrounding blank space, or raise InvalidPromptText.

    Line breaks inside the text are kept: Discord shows them, and Markdown too.
    """
    text = raw.strip()
    if not 1 <= len(text) <= TEXT_MAX_LENGTH:
        raise InvalidPromptText
    return text


def least_shown(usages: list[PromptUsage]) -> list[int]:
    """The IDs of the prompts shown the fewest times, so every prompt comes up before any comes back."""
    if not usages:
        return []
    fewest = min(usage.times_shown for usage in usages)
    return sorted(usage.prompt_id for usage in usages if usage.times_shown == fewest)
