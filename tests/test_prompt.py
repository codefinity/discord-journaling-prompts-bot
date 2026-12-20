"""The prompt's rules: its text, its review, and which prompts come up next."""

import pytest

from bot.core.domain.errors import InvalidPromptText, PromptNotPending
from bot.core.domain.prompt import (
    TEXT_MAX_LENGTH,
    Prompt,
    PromptStatus,
    PromptUsage,
    Verdict,
    clean_text,
    least_shown,
)

PENDING = Prompt(
    prompt_id=1,
    guild_id=1,
    channel_id=10,
    text="What made you smile today?",
    submitted_by=100,
    status=PromptStatus.PENDING,
    reviewed_by=None,
)


def test_clean_text_trims_the_ends_and_keeps_line_breaks_inside():
    assert clean_text("  What matters to you?\n\nWhy?  \n") == "What matters to you?\n\nWhy?"


@pytest.mark.parametrize("raw", ["", "   ", "\n\t", "x" * (TEXT_MAX_LENGTH + 1)])
def test_clean_text_refuses_blank_or_too_long_text(raw):
    with pytest.raises(InvalidPromptText):
        clean_text(raw)


def test_the_longest_text_is_allowed():
    assert clean_text("x" * TEXT_MAX_LENGTH) == "x" * TEXT_MAX_LENGTH


@pytest.mark.parametrize(("verdict", "status"), [(Verdict.APPROVE, PromptStatus.APPROVED), (Verdict.REJECT, PromptStatus.REJECTED)])
def test_a_review_records_the_verdict_and_the_reviewer(verdict, status):
    reviewed = PENDING.review(verdict, 900)

    assert (reviewed.status, reviewed.reviewed_by) == (status, 900)
    assert PENDING.status is PromptStatus.PENDING  # the original is unchanged


@pytest.mark.parametrize("status", [PromptStatus.APPROVED, PromptStatus.REJECTED])
def test_a_review_is_final(status):
    reviewed = PENDING.review(Verdict.APPROVE if status is PromptStatus.APPROVED else Verdict.REJECT, 900)

    with pytest.raises(PromptNotPending) as refusal:
        reviewed.review(Verdict.REJECT, 901)
    assert refusal.value.status is status


def test_least_shown_gives_the_prompts_shown_the_fewest_times():
    usages = [PromptUsage(3, 1), PromptUsage(1, 2), PromptUsage(7, 1), PromptUsage(4, 3)]

    assert least_shown(usages) == [3, 7]


def test_least_shown_gives_every_prompt_when_none_was_shown():
    assert least_shown([PromptUsage(2, 0), PromptUsage(1, 0)]) == [1, 2]


def test_least_shown_gives_nothing_without_prompts():
    assert least_shown([]) == []
