"""The seed script: adding the prompts of a file, approved, to each journaling server (Discord faked with httpx)."""

import asyncio
import json
import sqlite3

import httpx
import pytest

from bot.core.domain.prompt import TEXT_MAX_LENGTH
from scripts.seed_prompts import (
    DEFAULT_FILE,
    GUILD_VOICE,
    SeedError,
    channel_per_guild,
    load_seed_file,
    main,
    resolve_ids,
    seed,
)

BOT_ID = 111111111111111111
GUILD_ID = 222222222222222222
OTHER_GUILD_ID = 333333333333333333
VOICE_ID = 444444444444444444
OTHER_VOICE_ID = 444444444444444445
ELSEWHERE_VOICE_ID = 555555555555555555
TEXT_ID = 666666666666666666


def discord_answers(request: httpx.Request) -> httpx.Response:
    if request.headers.get("Authorization") != "Bot good-token":
        return httpx.Response(401)
    match request.url.path:
        case "/api/v10/users/@me":
            return httpx.Response(200, json={"id": str(BOT_ID)})
        case path if path.startswith("/api/v10/channels/"):
            channel_id = int(path.rsplit("/", 1)[1])
            channels = {
                VOICE_ID: {"type": GUILD_VOICE, "guild_id": str(GUILD_ID)},
                OTHER_VOICE_ID: {"type": GUILD_VOICE, "guild_id": str(GUILD_ID)},
                ELSEWHERE_VOICE_ID: {"type": GUILD_VOICE, "guild_id": str(OTHER_GUILD_ID)},
                TEXT_ID: {"type": 0, "guild_id": str(GUILD_ID)},
            }
            return httpx.Response(200, json=channels[channel_id]) if channel_id in channels else httpx.Response(404)
    return httpx.Response(404)


def resolve(channel_ids, *, token="good-token", guild_id=None, author_id=None):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(discord_answers)) as http:
            return await resolve_ids(channel_ids, token=token, guild_id=guild_id, author_id=author_id, http=http)

    return asyncio.run(run())


def rows(path, sql):
    with sqlite3.connect(path) as db:
        return db.execute(sql).fetchall()


# --- The file -------------------------------------------------------------------


def test_the_starter_file_holds_distinct_valid_prompts():
    prompts = load_seed_file(DEFAULT_FILE)

    assert len(prompts) >= 20
    assert all(1 <= len(prompt) <= TEXT_MAX_LENGTH for prompt in prompts)


def test_prompts_are_cleaned_as_if_submitted(tmp_path):
    path = tmp_path / "prompts.json"
    path.write_text(json.dumps(["  Why?\n"]), encoding="utf-8")

    assert load_seed_file(path) == ["Why?"]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('["Why?", "Why?"]', "same prompt twice"),
        ('["  "]', "1 to 1000 characters"),
        ('{"prompts": []}', "JSON list of prompts"),
        ("not json", "Could not read"),
    ],
)
def test_a_bad_file_is_refused(tmp_path, content, message):
    path = tmp_path / "prompts.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(SeedError, match=message):
        load_seed_file(path)


# --- Servers and author ---------------------------------------------------------


def test_discord_tells_each_channels_server_and_the_bots_id():
    guild_of, author_id = resolve([VOICE_ID, ELSEWHERE_VOICE_ID])

    assert guild_of == {VOICE_ID: GUILD_ID, ELSEWHERE_VOICE_ID: OTHER_GUILD_ID}
    assert author_id == BOT_ID


def test_the_options_spare_asking_discord():
    assert resolve([VOICE_ID], token="", guild_id=7, author_id=8) == ({VOICE_ID: 7}, 8)


@pytest.mark.parametrize(
    ("channel_ids", "token", "message"),
    [
        ([VOICE_ID], "bad-token", "refused the token"),
        ([VOICE_ID], "", "DISCORD_TOKEN is not set"),
        ([404], "good-token", "can't see channel 404"),
        ([TEXT_ID], "good-token", "not a voice channel"),
    ],
)
def test_problems_with_discord_are_explained(channel_ids, token, message):
    with pytest.raises(SeedError, match=message):
        resolve(channel_ids, token=token)


def test_each_server_records_its_channel_with_the_lowest_id():
    assert channel_per_guild({OTHER_VOICE_ID: GUILD_ID, VOICE_ID: GUILD_ID, ELSEWHERE_VOICE_ID: OTHER_GUILD_ID}) == {
        GUILD_ID: VOICE_ID,
        OTHER_GUILD_ID: ELSEWHERE_VOICE_ID,
    }


# --- Seeding --------------------------------------------------------------------


def test_seeding_adds_approved_prompts_to_each_server_once(tmp_path):
    path = tmp_path / "bot.db"
    channels = {GUILD_ID: VOICE_ID, OTHER_GUILD_ID: ELSEWHERE_VOICE_ID}

    first = asyncio.run(seed(path, ["One?", "Two?"], channels=channels, author_id=BOT_ID))
    again = asyncio.run(seed(path, ["One?", "Two?", "Three?"], channels=channels, author_id=BOT_ID))

    assert first == {GUILD_ID: 2, OTHER_GUILD_ID: 2}
    assert again == {GUILD_ID: 1, OTHER_GUILD_ID: 1}
    assert rows(path, "SELECT DISTINCT status, submitted_by, reviewed_by FROM prompts") == [("approved", BOT_ID, BOT_ID)]
    assert rows(path, f"SELECT text, channel_id FROM prompts WHERE guild_id = {GUILD_ID} ORDER BY id") == [
        ("One?", VOICE_ID),
        ("Two?", VOICE_ID),
        ("Three?", VOICE_ID),
    ]


def test_main_seeds_from_the_settings_and_the_options(tmp_path, monkeypatch, capsys):
    database = tmp_path / "seed.db"
    monkeypatch.setenv("DATABASE_PATH", str(database))
    monkeypatch.setenv("JOURNALING_CHANNEL_IDS", str(VOICE_ID))
    prompts = tmp_path / "prompts.json"
    prompts.write_text(json.dumps(["What went well today?"]), encoding="utf-8")

    main([str(prompts), "--channel", str(VOICE_ID), "--guild-id", str(GUILD_ID), "--author-id", "42"])

    assert rows(database, "SELECT guild_id, channel_id, text, status FROM prompts") == [
        (GUILD_ID, VOICE_ID, "What went well today?", "approved")
    ]
    assert f"Server {GUILD_ID}: added 1 prompt(s)" in capsys.readouterr().out


def test_main_needs_channels(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "seed.db"))
    monkeypatch.setenv("JOURNALING_CHANNEL_IDS", "")

    with pytest.raises(SystemExit, match="JOURNALING_CHANNEL_IDS"):
        main(["--guild-id", "1", "--author-id", "2"])
