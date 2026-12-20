"""Finds out who is calling the API, from the Discord OAuth2 access token they send.

Submitters and admins send `Authorization: Bearer <token>`, where the token is
a Discord OAuth2 access token with the `identify` scope, issued for this bot's
own application. Discord tells us whose token it is (GET /oauth2/@me).
Authentication ends here, in the driving adapter, with the member's Discord
user ID. Whether that member may submit a prompt, or approve one, is decided
by the use cases (authorization lives in the core).
"""

import hashlib
import time
from collections.abc import Callable
from typing import Protocol

import httpx

DISCORD_API = "https://discord.com/api/v10"

# How long a token that Discord accepted is trusted without asking again. It
# spares Discord's rate limits; a revoked token keeps working at most this long.
TOKEN_CACHE_SECONDS = 300.0
TOKEN_CACHE_MAX_ENTRIES = 10_000


class AuthenticationUnavailable(Exception):
    """The token cannot be checked right now: Discord is unreachable, or the bot is not connected yet."""


class Authenticator(Protocol):
    async def authenticate(self, token: str) -> int | None:
        """Return the Discord user ID the token belongs to, or None if it is not a valid token for this bot.

        Raises AuthenticationUnavailable if it cannot tell.
        """
        ...


class DiscordAuthenticator:
    def __init__(
        self,
        *,
        application_id: Callable[[], int | None],
        http: httpx.AsyncClient | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        # The bot learns its application ID when it logs in, which may be
        # after the API has started; hence a function rather than a value.
        self._application_id = application_id
        self._http = http if http is not None else httpx.AsyncClient(timeout=10.0)
        self._clock = clock
        # SHA-256 of the token -> (user ID, when to ask Discord again). Only
        # digests are kept, so the tokens themselves are not held in memory.
        self._cache: dict[str, tuple[int, float]] = {}

    async def close(self) -> None:
        await self._http.aclose()

    async def authenticate(self, token: str) -> int | None:
        key = hashlib.sha256(token.encode()).hexdigest()
        now = self._clock()
        cached = self._cache.get(key)
        if cached is not None and cached[1] > now:
            return cached[0]

        application_id = self._application_id()
        if application_id is None:
            raise AuthenticationUnavailable("the bot has not logged in to Discord yet")
        try:
            response = await self._http.get(f"{DISCORD_API}/oauth2/@me", headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError as error:
            raise AuthenticationUnavailable("could not reach Discord") from error
        if response.status_code == httpx.codes.UNAUTHORIZED:
            return None  # Not a token, expired or revoked.
        if response.status_code != httpx.codes.OK:
            raise AuthenticationUnavailable(f"Discord answered {response.status_code}")

        data = response.json()
        application = data.get("application") or {}
        user = data.get("user")  # Only there if the token has the identify scope.
        # A token issued for another application would let that application
        # act here in the member's name, so only this bot's tokens are accepted.
        if str(application.get("id")) != str(application_id) or not user:
            return None
        user_id = int(user["id"])

        if len(self._cache) >= TOKEN_CACHE_MAX_ENTRIES:
            self._cache = {k: v for k, v in self._cache.items() if v[1] > now}
            if len(self._cache) >= TOKEN_CACHE_MAX_ENTRIES:
                self._cache.clear()
        self._cache[key] = (user_id, now + TOKEN_CACHE_SECONDS)
        return user_id
