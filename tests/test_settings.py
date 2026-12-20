"""Reading the settings from .env, or from a profile's file such as .env.dev."""

from pathlib import Path

import pytest

from main import DEFAULT_API_PORT, load_settings, main, parse_channel_ids, parse_port

REAL = "DISCORD_TOKEN=real-token\nJOURNALING_CHANNEL_IDS=1,2\n"
TEST = "DISCORD_TOKEN=test-token\nJOURNALING_CHANNEL_IDS=3\n"


def write(directory, name, text):
    (directory / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("123", {123}),
        ("123,456", {123, 456}),
        (" 123 , 456 ", {123, 456}),
        ("123,456,", {123, 456}),  # a trailing comma is fine
        ("123,123", {123}),
    ],
)
def test_parses_channel_ids(raw, expected):
    assert parse_channel_ids(raw) == frozenset(expected)


@pytest.mark.parametrize("raw", ["", "  ", ",", "abc", "123,abc", "123;456", "-5", "12.5", '"123"'])
def test_refuses_anything_but_channel_ids(raw):
    with pytest.raises(ValueError):
        parse_channel_ids(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("", DEFAULT_API_PORT), ("  ", DEFAULT_API_PORT), ("8080", 8080), (" 1 ", 1), ("65535", 65535)],
)
def test_parses_a_port(raw, expected):
    assert parse_port(raw) == expected


@pytest.mark.parametrize("raw", ["0", "65536", "-1", "http", "80.5", '"8000"'])
def test_refuses_anything_but_a_port(raw):
    with pytest.raises(ValueError):
        parse_port(raw)


def test_reads_env_by_default(tmp_path):
    write(tmp_path, ".env", REAL)

    settings = load_settings(environ={}, directory=tmp_path)

    assert (settings.token, settings.journaling_channel_ids) == ("real-token", {1, 2})
    assert (settings.database_path, settings.api_host, settings.api_port) == (Path("bot.db"), "127.0.0.1", DEFAULT_API_PORT)


def test_journaling_channels_are_required(tmp_path):
    write(tmp_path, ".env", "DISCORD_TOKEN=real-token\n")

    with pytest.raises(SystemExit, match="JOURNALING_CHANNEL_IDS must list"):
        load_settings(environ={}, directory=tmp_path)


@pytest.mark.parametrize(
    ("line", "expected"), [("", set()), ("ADMIN_CHANNEL_IDS=\n", set()), ("ADMIN_CHANNEL_IDS=7, 8\n", {7, 8})]
)
def test_admin_channels_are_optional(tmp_path, line, expected):
    write(tmp_path, ".env", REAL + line)

    assert load_settings(environ={}, directory=tmp_path).admin_channel_ids == frozenset(expected)


def test_admin_channels_must_be_channel_ids(tmp_path):
    write(tmp_path, ".env", REAL + "ADMIN_CHANNEL_IDS=admins\n")

    with pytest.raises(SystemExit, match="ADMIN_CHANNEL_IDS must list"):
        load_settings(environ={}, directory=tmp_path)


def test_a_journaling_channel_cannot_be_an_admin_channel(tmp_path):
    write(tmp_path, ".env", REAL + "ADMIN_CHANNEL_IDS=7,2\n")

    with pytest.raises(SystemExit, match="Channel 2 is in both"):
        load_settings(environ={}, directory=tmp_path)


def test_a_missing_token_is_refused(tmp_path):
    write(tmp_path, ".env", "JOURNALING_CHANNEL_IDS=1\n")

    with pytest.raises(SystemExit, match=r"DISCORD_TOKEN is not set\. Add the bot's token to the \.env file"):
        load_settings(environ={}, directory=tmp_path)


def test_environment_variables_win_over_the_file(tmp_path):
    write(tmp_path, ".env", REAL + "API_PORT=9000\n")

    settings = load_settings(environ={"API_PORT": "9100"}, directory=tmp_path)

    assert settings.api_port == 9100


def test_a_profile_reads_only_its_own_file_and_has_its_own_database(tmp_path):
    write(tmp_path, ".env", REAL + "DATABASE_PATH=real.db\nAPI_PORT=9000\n")
    write(tmp_path, ".env.dev", TEST)

    settings = load_settings("dev", environ={}, directory=tmp_path)

    assert (settings.token, settings.journaling_channel_ids) == ("test-token", {3})
    assert settings.database_path == Path("bot-dev.db")
    assert settings.api_port == DEFAULT_API_PORT  # not .env's 9000


def test_a_profile_works_without_env(tmp_path):
    write(tmp_path, ".env.dev", TEST + "API_PORT=8001\n")

    assert load_settings("dev", environ={}, directory=tmp_path).api_port == 8001


def test_a_profile_without_its_file_is_refused(tmp_path):
    write(tmp_path, ".env", REAL)

    with pytest.raises(SystemExit, match=r"no \.env\.dev file .* Copy \.env\.example to \.env\.dev"):
        load_settings("dev", environ={}, directory=tmp_path)


def test_a_missing_token_names_the_profile_file(tmp_path):
    write(tmp_path, ".env.dev", "JOURNALING_CHANNEL_IDS=3\n")

    with pytest.raises(SystemExit, match=r"to the \.env\.dev file"):
        load_settings("dev", environ={}, directory=tmp_path)


def test_a_profile_may_use_the_bot_and_channels_of_env_with_its_own_database(tmp_path):
    write(tmp_path, ".env", REAL)
    write(tmp_path, ".env.dev", REAL)

    settings = load_settings("dev", environ={}, directory=tmp_path)

    assert (settings.token, settings.journaling_channel_ids) == ("real-token", {1, 2})
    assert settings.database_path == Path("bot-dev.db")


@pytest.mark.parametrize(
    ("real_database", "test_database"),
    [("", "DATABASE_PATH=bot.db\n"), ("DATABASE_PATH={shared}\n", "DATABASE_PATH={shared}\n")],
)
def test_a_profile_with_the_real_database_is_refused(tmp_path, real_database, test_database):
    shared = tmp_path / "shared.db"
    write(tmp_path, ".env", REAL + real_database.format(shared=shared))
    write(tmp_path, ".env.dev", TEST + test_database.format(shared=shared))

    with pytest.raises(SystemExit, match="same database as .env"):
        load_settings("dev", environ={}, directory=tmp_path)


@pytest.mark.parametrize("profile", ["Dev", "../dev", "", "dev.local", "-dev"])
def test_refuses_anything_but_a_simple_profile_name(tmp_path, profile):
    with pytest.raises(SystemExit, match="not a profile name"):
        load_settings(profile, environ={}, directory=tmp_path)


def test_main_takes_the_profile_from_the_command_line():
    with pytest.raises(SystemExit, match=r"no \.env\.nosuchprofile file"):
        main(["--profile", "nosuchprofile"])
