"""The REST API: submit journaling prompts, and approve or reject them (driving adapter).

Every route except /health needs a Discord OAuth2 access token (see auth.py).
The routes call the core only through driving ports, like the Discord adapter.
docs/API.md describes the routes; FastAPI also serves them at /docs.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from bot.adapters.driving.api.auth import AuthenticationUnavailable, Authenticator
from bot.adapters.driving.api.errors import domain_error_handler
from bot.adapters.driving.api.schemas import (
    MAX_ID,
    Channel,
    Problem,
    Prompt,
    ReviewedPrompt,
    SubmitPromptBody,
    SubmittedPrompt,
)
from bot.adapters.driving.api.use_cases import ApiUseCases
from bot.core.domain.errors import DomainError
from bot.core.domain.prompt import PromptStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewPromptRequest, SubmitPromptRequest
from bot.core.ports.driving.queries.curation import ListGuildPromptsRequest, ListMyPromptsRequest
from bot.core.ports.driving.queries.journaling import ListJournalingChannelsRequest

DESCRIPTION = """\
Submit journaling prompts for the bot's servers, and approve or reject them.

Send a Discord OAuth2 access token with the `identify` scope, issued for the
bot's application, as `Authorization: Bearer <token>`. Anyone who can see a
journaling voice channel can submit prompts for its server. The server's
admins (members who can see its admin channel, or have Manage Server) approve
or reject them.
"""

# Path parameters outside this range would overflow SQLite's integers.
PromptId = Annotated[int, Path(gt=0, le=MAX_ID)]
GuildId = Annotated[int, Path(gt=0, le=MAX_ID)]

_REFUSALS: dict[int | str, dict] = {
    status.HTTP_401_UNAUTHORIZED: {"model": Problem, "description": "No valid Discord token"},
    status.HTTP_403_FORBIDDEN: {"model": Problem, "description": "Not allowed"},
    status.HTTP_404_NOT_FOUND: {"model": Problem, "description": "No such channel or prompt"},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Problem, "description": "Discord not reachable yet"},
}


def create_app(
    use_cases: ApiUseCases,
    authenticator: Authenticator,
    *,
    is_bot_ready: Callable[[], bool] = lambda: True,
) -> FastAPI:
    """Build the API. is_bot_ready tells whether the Discord client is connected and its cache filled."""
    app = FastAPI(title="Journaling prompts bot API", version="1.0", description=DESCRIPTION)
    app.add_exception_handler(DomainError, domain_error_handler)
    bearer = HTTPBearer(
        auto_error=False,
        description="A Discord OAuth2 access token with the identify scope, issued for the bot's application.",
    )

    async def current_user(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> int:
        """The Discord user ID of the member calling, from their token."""
        if credentials is None:
            raise _unauthorized("Send a Discord access token as 'Authorization: Bearer <token>'.")
        # Until the client is ready, the bot cannot see channels or members,
        # and every check would wrongly refuse.
        if not is_bot_ready():
            raise _unavailable("The bot is still connecting to Discord. Try again in a moment.")
        try:
            user_id = await authenticator.authenticate(credentials.credentials)
        except AuthenticationUnavailable:
            raise _unavailable("Couldn't check your token with Discord. Try again in a moment.") from None
        if user_id is None:
            raise _unauthorized(
                "That token is not valid: it has expired or been revoked, lacks the identify scope, "
                "or was issued for another application."
            )
        return user_id

    CurrentUser = Annotated[int, Depends(current_user)]

    @app.get("/health", tags=["status"])
    async def health() -> dict[str, str]:
        """Whether the API is up, and the bot connected to Discord. Needs no token."""
        return {"status": "ok", "discord": "connected" if is_bot_ready() else "connecting"}

    @app.get("/channels", tags=["channels"], responses=_REFUSALS)
    async def list_channels(user_id: CurrentUser) -> list[Channel]:
        """The journaling voice channels you can see, and so submit prompts from."""
        channels = await use_cases.list_journaling_channels.execute(ListJournalingChannelsRequest(user_id=user_id))
        return [Channel.of(channel) for channel in channels]

    @app.post(
        "/prompts",
        tags=["submitters"],
        status_code=status.HTTP_201_CREATED,
        responses={**_REFUSALS, status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": Problem}},
    )
    async def submit_prompt(body: SubmitPromptBody, user_id: CurrentUser) -> SubmittedPrompt:
        """Submit a prompt for the server of a journaling channel. Members get it once an admin approves it."""
        prompt_id = await use_cases.submit_prompt.execute(
            SubmitPromptRequest(actor_id=user_id, channel_id=body.channel_id, text=body.text)
        )
        return SubmittedPrompt(id=prompt_id, status=PromptStatus.PENDING)

    @app.get("/prompts/mine", tags=["submitters"], responses=_REFUSALS)
    async def list_my_prompts(user_id: CurrentUser) -> list[Prompt]:
        """The prompts you submitted, oldest first, with their review and reactions."""
        prompts = await use_cases.list_my_prompts.execute(ListMyPromptsRequest(actor_id=user_id))
        return [Prompt.of(prompt) for prompt in prompts]

    @app.get("/guilds/{guild_id}/prompts", tags=["admins"], responses=_REFUSALS)
    async def list_guild_prompts(
        guild_id: GuildId,
        user_id: CurrentUser,
        prompt_status: Annotated[
            PromptStatus | None, Query(alias="status", description="Only prompts with this status.")
        ] = None,
    ) -> list[Prompt]:
        """A server's prompts, oldest first: for example `?status=pending` for those to review."""
        prompts = await use_cases.list_guild_prompts.execute(
            ListGuildPromptsRequest(actor_id=user_id, guild_id=guild_id, status=prompt_status)
        )
        return [Prompt.of(prompt) for prompt in prompts]

    async def review(prompt_id: int, user_id: int, verdict: Verdict) -> ReviewedPrompt:
        await use_cases.review_prompt.execute(ReviewPromptRequest(actor_id=user_id, prompt_id=prompt_id, verdict=verdict))
        reviewed = PromptStatus.APPROVED if verdict is Verdict.APPROVE else PromptStatus.REJECTED
        return ReviewedPrompt(id=prompt_id, status=reviewed)

    review_refusals = {**_REFUSALS, status.HTTP_409_CONFLICT: {"model": Problem}}

    @app.post("/prompts/{prompt_id}/approve", tags=["admins"], responses=review_refusals)
    async def approve_prompt(prompt_id: PromptId, user_id: CurrentUser) -> ReviewedPrompt:
        """Approve a pending prompt. Members of its server start to get it from /journalingprompt."""
        return await review(prompt_id, user_id, Verdict.APPROVE)

    @app.post("/prompts/{prompt_id}/reject", tags=["admins"], responses=review_refusals)
    async def reject_prompt(prompt_id: PromptId, user_id: CurrentUser) -> ReviewedPrompt:
        """Reject a pending prompt. It is never shown."""
        return await review(prompt_id, user_id, Verdict.REJECT)

    return app


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def _unavailable(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail, headers={"Retry-After": "5"})
