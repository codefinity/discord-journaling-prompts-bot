"""The prompt card's buttons, and the messages for every refusal (no connection to Discord)."""

import asyncio

import pytest

from bot.adapters.driving.api.errors import describe
from bot.adapters.driving.discord.ui.messages import explain
from bot.adapters.driving.discord.ui.prompt import CARD_TITLE, ReactionButton, prompt_embed, prompt_view, reaction_message
from bot.core.domain import errors
from bot.core.domain.errors import DomainError, PromptNotPending
from bot.core.domain.prompt import PromptStatus, Reaction
from bot.core.ports.driving.queries.journaling import PromptCard

CARD = PromptCard(
    prompt_id=7,
    guild_id=1234567890123456789,
    text="What would you do if you knew you couldn't fail?",
    submitted_by=987654321098765432,
    likes=3,
    dislikes=0,
)


@pytest.mark.parametrize("reaction", list(Reaction))
def test_a_reaction_button_carries_its_prompt_and_reaction(reaction):
    custom_id = ReactionButton(7, reaction).custom_id
    match = ReactionButton.__discord_ui_compiled_template__.fullmatch(custom_id)

    button = asyncio.run(ReactionButton.from_custom_id(None, None, match))

    assert (button.prompt_id, button.reaction) == (7, reaction)


def test_the_card_shows_the_prompt_and_who_contributed_it():
    embed = prompt_embed(CARD)

    assert (embed.title, embed.description) == (CARD_TITLE, CARD.text)
    assert [(field.name, field.value) for field in embed.fields] == [("Contributed by", "<@987654321098765432>")]
    assert "never who" in embed.footer.text


def test_the_buttons_show_counts_once_someone_has_reacted():
    like, dislike = prompt_view(CARD).children

    assert (like.custom_id, like.item.label, str(like.item.emoji)) == ("journaling:react:7:like", "Like (3)", "👍")
    assert (dislike.custom_id, dislike.item.label, str(dislike.item.emoji)) == ("journaling:react:7:dislike", "Dislike", "👎")


@pytest.mark.parametrize(("reaction", "word"), [(Reaction.LIKE, "liked"), (Reaction.DISLIKE, "disliked")])
def test_the_member_is_told_what_they_chose(reaction, word):
    assert reaction_message(reaction).startswith(f"You {word} this prompt.")


def domain_errors():
    for name in dir(errors):
        value = getattr(errors, name)
        if isinstance(value, type) and issubclass(value, DomainError) and value is not DomainError:
            yield value(PromptStatus.APPROVED) if value is PromptNotPending else value()


@pytest.mark.parametrize("error", list(domain_errors()), ids=lambda error: type(error).__name__)
def test_every_refusal_has_its_own_message_in_discord_and_in_the_api(error):
    assert explain(error) != explain(DomainError())
    status, detail = describe(error)
    assert (status, detail) != describe(DomainError())
    assert 400 <= status < 500
