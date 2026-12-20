"""The REST API, over the real use cases (wired by main.build_use_cases) and fake driven ports."""

import pytest
from fastapi.testclient import TestClient

from bot.adapters.driving.api.app import create_app
from bot.adapters.driving.api.auth import AuthenticationUnavailable
from bot.core.domain.prompt import PromptStatus
from main import build_use_cases
from tests.fakes import (
    ADMIN_CHANNEL_IDS,
    ADMIN_ID,
    CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    JOURNALING_CHANNEL_IDS,
    MANAGER_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_GUILD_ID,
    PLAIN_VOICE_CHANNEL_ID,
    add_prompt,
)

MEMBER = {"Authorization": "Bearer member-token"}
ADMIN = {"Authorization": "Bearer admin-token"}
MANAGER = {"Authorization": "Bearer manager-token"}


class FakeAuthenticator:
    def __init__(self) -> None:
        self.tokens = {"member-token": MEMBER_ID, "admin-token": ADMIN_ID, "manager-token": MANAGER_ID}
        self.unavailable = False

    async def authenticate(self, token):
        if self.unavailable:
            raise AuthenticationUnavailable("Discord is down")
        return self.tokens.get(token)


class Bot:
    ready = True


@pytest.fixture
def authenticator():
    return FakeAuthenticator()


@pytest.fixture
def bot():
    return Bot()


@pytest.fixture
def api(platform, store, authenticator, bot):
    _, api_use_cases = build_use_cases(
        platform=platform,
        prompts=store,
        showings=store,
        reactions=store,
        reader=store,
        journaling_channel_ids=JOURNALING_CHANNEL_IDS,
        admin_channel_ids=ADMIN_CHANNEL_IDS,
    )
    app = create_app(api_use_cases, authenticator, is_bot_ready=lambda: bot.ready)
    with TestClient(app) as client:
        yield client


def submit(api, channel_id=CHANNEL_ID, text="What would you tell your younger self?", headers=MEMBER):
    return api.post("/prompts", json={"channel_id": channel_id, "text": text}, headers=headers)


# --- Authentication -----------------------------------------------------------


def test_health_needs_no_token(api, bot):
    assert api.get("/health").json() == {"status": "ok", "discord": "connected"}
    bot.ready = False
    assert api.get("/health").json() == {"status": "ok", "discord": "connecting"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/channels"),
        ("post", "/prompts"),
        ("get", "/prompts/mine"),
        ("get", f"/guilds/{GUILD_ID}/prompts"),
        ("post", "/prompts/1/approve"),
        ("post", "/prompts/1/reject"),
    ],
)
def test_every_route_needs_a_discord_token(api, method, path):
    for headers in ({}, {"Authorization": "Bearer not-a-real-token"}, {"Authorization": "Basic abc"}):
        response = api.request(method, path, headers=headers)
        assert response.status_code == 401, headers
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_the_api_waits_for_the_bot_to_connect(api, bot):
    bot.ready = False
    response = api.get("/channels", headers=MEMBER)
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"


def test_the_api_says_so_when_discord_cannot_check_a_token(api, authenticator):
    authenticator.unavailable = True
    assert api.get("/channels", headers=MEMBER).status_code == 503


# --- Submitters ---------------------------------------------------------------


def test_lists_the_journaling_channels_the_caller_can_see_with_ids_as_strings(api):
    response = api.get("/channels", headers=MEMBER)

    assert response.status_code == 200
    assert response.json() == [
        {"id": str(OTHER_CHANNEL_ID), "guild_id": str(GUILD_ID), "name": "evening pages"},
        {"id": str(ELSEWHERE_CHANNEL_ID), "guild_id": str(OTHER_GUILD_ID), "name": "Morning pages"},
        {"id": str(CHANNEL_ID), "guild_id": str(GUILD_ID), "name": "Quiet writing"},
    ]


def test_submitting_a_prompt_returns_its_id_and_pending_status(api, store):
    response = submit(api, channel_id=str(CHANNEL_ID))  # a snowflake may come as a string

    assert response.status_code == 201
    prompt_id = response.json()["id"]
    assert response.json() == {"id": prompt_id, "status": "pending"}
    assert (store.prompts[prompt_id].submitted_by, store.prompts[prompt_id].guild_id) == (MEMBER_ID, GUILD_ID)


def test_a_submitter_follows_their_prompts(api):
    prompt_id = submit(api).json()["id"]

    [prompt] = api.get("/prompts/mine", headers=MEMBER).json()

    assert prompt["id"] == prompt_id
    assert (prompt["status"], prompt["text"]) == ("pending", "What would you tell your younger self?")
    assert (prompt["guild_id"], prompt["channel_id"]) == (str(GUILD_ID), str(CHANNEL_ID))
    assert prompt["submitted_by"] == str(MEMBER_ID)
    assert (prompt["reviewed_by"], prompt["reviewed_at"]) == (None, None)
    assert (prompt["times_shown"], prompt["likes"], prompt["dislikes"]) == (0, 0, 0)


@pytest.mark.parametrize(
    ("channel_id", "status", "error"),
    [
        (PLAIN_VOICE_CHANNEL_ID, 404, "NotAJournalingChannel"),
        (HIDDEN_CHANNEL_ID, 403, "CannotViewChannel"),
    ],
)
def test_submitting_from_a_channel_the_caller_may_not_use_is_refused(api, store, channel_id, status, error):
    response = submit(api, channel_id=channel_id)

    assert response.status_code == status
    assert response.json()["error"] == error
    assert store.prompts == {}


@pytest.mark.parametrize("text", ["   ", "x" * 1001])
def test_submitting_a_blank_or_too_long_prompt_is_refused(api, text):
    response = submit(api, text=text)

    assert response.status_code == 422
    assert response.json() == {"detail": "The prompt must be 1 to 1000 characters long.", "error": "InvalidPromptText"}


def test_submitting_without_a_channel_is_refused(api):
    response = api.post("/prompts", json={"text": "Why?"}, headers=MEMBER)
    assert response.status_code == 422


# --- Admins -------------------------------------------------------------------


def test_an_admin_lists_the_pending_prompts_of_a_server(api, store):
    pending = add_prompt(store, status=PromptStatus.PENDING)
    add_prompt(store, status=PromptStatus.APPROVED)

    response = api.get(f"/guilds/{GUILD_ID}/prompts", params={"status": "pending"}, headers=ADMIN)

    assert response.status_code == 200
    assert [prompt["id"] for prompt in response.json()] == [pending]


def test_listing_with_an_unknown_status_is_refused(api):
    response = api.get(f"/guilds/{GUILD_ID}/prompts", params={"status": "maybe"}, headers=ADMIN)
    assert response.status_code == 422


def test_a_member_who_is_not_an_admin_cannot_list_a_servers_prompts(api):
    response = api.get(f"/guilds/{GUILD_ID}/prompts", headers=MEMBER)

    assert response.status_code == 403
    assert response.json()["error"] == "NotAnAdmin"


@pytest.mark.parametrize(("action", "status"), [("approve", "approved"), ("reject", "rejected")])
@pytest.mark.parametrize(("headers", "admin_id"), [(ADMIN, ADMIN_ID), (MANAGER, MANAGER_ID)])
def test_an_admin_reviews_a_prompt(api, store, action, status, headers, admin_id):
    prompt_id = submit(api).json()["id"]

    response = api.post(f"/prompts/{prompt_id}/{action}", headers=headers)

    assert response.status_code == 200
    assert response.json() == {"id": prompt_id, "status": status}
    assert store.prompts[prompt_id].reviewed_by == admin_id
    [mine] = api.get("/prompts/mine", headers=MEMBER).json()
    assert (mine["status"], mine["reviewed_by"]) == (status, str(admin_id))


def test_reviewing_twice_is_refused(api):
    prompt_id = submit(api).json()["id"]
    api.post(f"/prompts/{prompt_id}/approve", headers=ADMIN)

    response = api.post(f"/prompts/{prompt_id}/reject", headers=MANAGER)

    assert response.status_code == 409
    assert response.json() == {"detail": "That prompt has already been approved.", "error": "PromptNotPending"}


def test_a_member_who_is_not_an_admin_cannot_review(api, store):
    prompt_id = submit(api).json()["id"]

    response = api.post(f"/prompts/{prompt_id}/approve", headers=MEMBER)

    assert response.status_code == 403
    assert store.prompts[prompt_id].status is PromptStatus.PENDING


def test_reviewing_an_unknown_prompt_is_refused(api):
    response = api.post("/prompts/404/approve", headers=ADMIN)
    assert (response.status_code, response.json()["error"]) == (404, "PromptNotFound")


def test_the_openapi_document_describes_the_bearer_token(api):
    schema = api.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


@pytest.mark.parametrize("path", ["/prompts/0/approve", f"/prompts/{2**63}/approve", f"/prompts/{10**30}/reject"])
def test_a_prompt_id_out_of_range_is_refused_before_the_database(api, path):
    assert api.post(path, headers=ADMIN).status_code == 422


def test_a_discord_id_out_of_range_is_refused_before_the_database(api):
    assert api.get(f"/guilds/{2**64}/prompts", headers=ADMIN).status_code == 422
    assert submit(api, channel_id=2**64).status_code == 422
