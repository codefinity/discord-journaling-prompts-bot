"""Turns the core's refusals into HTTP responses."""

from fastapi import Request, status
from fastapi.responses import JSONResponse

from bot.core.domain.errors import (
    CannotViewChannel,
    DomainError,
    InvalidPromptText,
    NotAJournalingChannel,
    NotAnAdmin,
    PromptNotFound,
    PromptNotPending,
    PromptNotShown,
)
from bot.core.domain.prompt import TEXT_MAX_LENGTH


def describe(error: DomainError) -> tuple[int, str]:
    """The HTTP status and the message for a refusal."""
    match error:
        case InvalidPromptText():
            return status.HTTP_422_UNPROCESSABLE_CONTENT, f"The prompt must be 1 to {TEXT_MAX_LENGTH} characters long."
        case NotAJournalingChannel():
            return status.HTTP_404_NOT_FOUND, "That channel is not a journaling voice channel the bot can see."
        case CannotViewChannel():
            return status.HTTP_403_FORBIDDEN, (
                "You can only submit prompts from a journaling channel you can see, in a server you are in."
            )
        case NotAnAdmin():
            return status.HTTP_403_FORBIDDEN, (
                "Only admins of the server can review and list its prompts: members who can see its "
                "admin channel, or who have the Manage Server permission."
            )
        case PromptNotFound():
            return status.HTTP_404_NOT_FOUND, "There is no prompt with that ID."
        case PromptNotPending(status=prompt_status):
            return status.HTTP_409_CONFLICT, f"That prompt has already been {prompt_status}."
        case PromptNotShown():
            return status.HTTP_403_FORBIDDEN, "That prompt has not been posted in that channel."
        case _:
            return status.HTTP_400_BAD_REQUEST, "The request was refused."


async def domain_error_handler(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    status_code, detail = describe(error)
    return JSONResponse(status_code=status_code, content={"detail": detail, "error": type(error).__name__})
