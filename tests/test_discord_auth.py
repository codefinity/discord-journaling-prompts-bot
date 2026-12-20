"""Checking the API caller's Discord OAuth2 token, with Discord's answers faked by httpx.MockTransport."""

import asyncio

import httpx
import pytest

from bot.adapters.driving.api.auth import TOKEN_CACHE_SECONDS, AuthenticationUnavailable, DiscordAuthenticator

APPLICATION_ID = 111111111111111111
USER_ID = 222222222222222222


def oauth2_me(application_id=APPLICATION_ID, user_id: int | None = USER_ID) -> dict:
    data = {"application": {"id": str(application_id)}, "scopes": ["identify"], "expires": "2026-12-27T00:00:00+00:00"}
    if user_id is not None:
        data["user"] = {"id": str(user_id), "username": "someone"}
    return data


class Discord:
    """Answers GET /oauth2/@me, and remembers the requests."""

    def __init__(self, response: httpx.Response | Exception) -> None:
        self.response = response
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def authenticate(discord: Discord, token="token", *, clock=None, application_id=APPLICATION_ID, times=1):
    async def run():
        authenticator = DiscordAuthenticator(
            application_id=lambda: application_id,
            http=httpx.AsyncClient(transport=httpx.MockTransport(discord)),
            clock=clock or Clock(),
        )
        try:
            return [await authenticator.authenticate(token) for _ in range(times)]
        finally:
            await authenticator.close()

    results = asyncio.run(run())
    return results[0] if times == 1 else results


def test_a_token_for_this_bot_gives_the_users_id():
    discord = Discord(httpx.Response(200, json=oauth2_me()))

    assert authenticate(discord, "abc") == USER_ID
    [request] = discord.requests
    assert request.url == "https://discord.com/api/v10/oauth2/@me"
    assert request.headers["Authorization"] == "Bearer abc"


def test_a_token_is_checked_with_discord_once_in_a_while():
    discord = Discord(httpx.Response(200, json=oauth2_me()))
    clock = Clock()

    async def run():
        authenticator = DiscordAuthenticator(
            application_id=lambda: APPLICATION_ID,
            http=httpx.AsyncClient(transport=httpx.MockTransport(discord)),
            clock=clock,
        )
        first = await authenticator.authenticate("abc")
        clock.now += TOKEN_CACHE_SECONDS - 1
        cached = await authenticator.authenticate("abc")
        requests_while_cached = len(discord.requests)
        clock.now += 2
        rechecked = await authenticator.authenticate("abc")
        await authenticator.close()
        return first, cached, requests_while_cached, rechecked

    assert asyncio.run(run()) == (USER_ID, USER_ID, 1, USER_ID)
    assert len(discord.requests) == 2


def test_an_expired_or_revoked_token_is_refused():
    assert authenticate(Discord(httpx.Response(401, json={"message": "401: Unauthorized"}))) is None


def test_a_refused_token_is_not_cached():
    discord = Discord(httpx.Response(401))
    assert authenticate(discord, times=2) == [None, None]
    assert len(discord.requests) == 2


def test_a_token_issued_for_another_application_is_refused():
    assert authenticate(Discord(httpx.Response(200, json=oauth2_me(application_id=333)))) is None


def test_a_token_without_the_identify_scope_is_refused():
    assert authenticate(Discord(httpx.Response(200, json=oauth2_me(user_id=None)))) is None


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(429, json={"retry_after": 1}), httpx.ConnectError("no network")],
)
def test_it_says_so_when_discord_cannot_tell(response):
    with pytest.raises(AuthenticationUnavailable):
        authenticate(Discord(response))


def test_it_says_so_before_the_bot_knows_its_application_id():
    discord = Discord(httpx.Response(200, json=oauth2_me()))
    with pytest.raises(AuthenticationUnavailable):
        authenticate(discord, application_id=None)
    assert discord.requests == []
