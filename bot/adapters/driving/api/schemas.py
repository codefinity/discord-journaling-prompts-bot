"""The API's request and response bodies.

Discord IDs (snowflakes) go out as strings, as Discord's own API sends them:
they can exceed the largest integer JavaScript represents exactly. They come
in as strings or numbers.
"""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, PlainSerializer

from bot.core.domain.prompt import TEXT_MAX_LENGTH, PromptStatus
from bot.core.ports.driving.queries.curation import PromptSummary
from bot.core.ports.driving.queries.journaling import JournalingChannel

# Discord IDs and the database's integers are signed 64-bit.
MAX_ID = 2**63 - 1

Snowflake = Annotated[int, Field(gt=0, le=MAX_ID), PlainSerializer(str, return_type=str, when_used="json")]


class SubmitPromptBody(BaseModel):
    channel_id: Snowflake = Field(
        description="A journaling voice channel you can see. The prompt is for that channel's server."
    )
    text: str = Field(description=f"1 to {TEXT_MAX_LENGTH} characters. Discord Markdown and line breaks are kept.")


class SubmittedPrompt(BaseModel):
    id: int
    status: PromptStatus


class ReviewedPrompt(BaseModel):
    id: int
    status: PromptStatus


class Channel(BaseModel):
    id: Snowflake
    guild_id: Snowflake
    name: str

    @classmethod
    def of(cls, channel: JournalingChannel) -> "Channel":
        return cls(id=channel.channel_id, guild_id=channel.guild_id, name=channel.name)


class Prompt(BaseModel):
    id: int
    guild_id: Snowflake
    channel_id: Snowflake = Field(description="The journaling channel it was submitted from.")
    text: str
    status: PromptStatus
    submitted_by: Snowflake
    submitted_at: datetime
    reviewed_by: Snowflake | None
    reviewed_at: datetime | None
    times_shown: int = Field(description="How many times it was posted in a journaling channel.")
    likes: int
    dislikes: int

    @classmethod
    def of(cls, prompt: PromptSummary) -> "Prompt":
        return cls(
            id=prompt.prompt_id,
            guild_id=prompt.guild_id,
            channel_id=prompt.channel_id,
            text=prompt.text,
            status=prompt.status,
            submitted_by=prompt.submitted_by,
            submitted_at=prompt.submitted_at,
            reviewed_by=prompt.reviewed_by,
            reviewed_at=prompt.reviewed_at,
            times_shown=prompt.times_shown,
            likes=prompt.likes,
            dislikes=prompt.dislikes,
        )


class Problem(BaseModel):
    """The body of every refusal."""

    detail: str
    error: str | None = Field(default=None, description="The refusal's name, such as NotAnAdmin.")
