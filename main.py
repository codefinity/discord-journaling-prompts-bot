"""Starts the bot and its API.

This is the composition root: the only place that reads the configuration and
decides which adapters the core uses. The Discord client and the API run in
one process, on one event loop, and share the same use cases.
"""

import argparse
import asyncio
import logging
import os
import random
import re
from collections import ChainMap
from collections.abc import Callable, Mapping, Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path

import discord
import uvicorn
from dotenv import dotenv_values

from bot.adapters.driven.discord.chat_platform import DiscordChatPlatform
from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.prompt_reactions import SqlAlchemyPromptReactions
from bot.adapters.driven.sqlalchemy.prompt_repository import SqlAlchemyPromptRepository
from bot.adapters.driven.sqlalchemy.prompt_showings import SqlAlchemyPromptShowings
from bot.adapters.driven.sqlite.prompt_reader import SqlitePromptReader
from bot.adapters.driving.api.app import create_app
from bot.adapters.driving.api.auth import DiscordAuthenticator
from bot.adapters.driving.api.use_cases import ApiUseCases
from bot.adapters.driving.discord.client import JournalingClient
from bot.adapters.driving.discord.ui.review import PostReviewCards
from bot.adapters.driving.discord.use_cases import DiscordUseCases
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.prompt_reactions import PromptReactions
from bot.core.ports.driven.prompt_reader import PromptReader
from bot.core.ports.driven.prompt_repository import PromptRepository
from bot.core.ports.driven.prompt_showings import PromptShowings
from bot.core.ports.driving.commands.curation import SubmitPromptUseCase
from bot.core.use_cases.commands.react_to_prompt import ReactToPrompt
from bot.core.use_cases.commands.review_prompt import ReviewPrompt
from bot.core.use_cases.commands.show_prompt import ShowPrompt
from bot.core.use_cases.commands.submit_prompt import SubmitPrompt
from bot.core.use_cases.queries.get_prompt_card import GetPromptCard
from bot.core.use_cases.queries.get_review_card import GetReviewCard
from bot.core.use_cases.queries.list_guild_prompts import ListGuildPrompts
from bot.core.use_cases.queries.list_journaling_channels import ListJournalingChannels
from bot.core.use_cases.queries.list_my_prompts import ListMyPrompts

log = logging.getLogger(__name__)

DEFAULT_API_HOST = "127.0.0.1"
DEFAULT_API_PORT = 8000
PROJECT_DIR = Path(__file__).resolve().parent
PROFILE_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")


@dataclass(frozen=True)
class Settings:
    token: str
    journaling_channel_ids: frozenset[int]
    admin_channel_ids: frozenset[int]
    database_path: Path
    api_host: str
    api_port: int


def parse_channel_ids(raw: str) -> frozenset[int]:
    """Parse channel IDs separated by commas, or raise ValueError.

    Spaces and empty entries (such as a trailing comma) are ignored.
    """
    entries = [entry.strip() for entry in raw.split(",") if entry.strip()]
    if not entries or not all(entry.isdecimal() for entry in entries):
        raise ValueError(f"not a list of channel IDs: {raw!r}")
    return frozenset(int(entry) for entry in entries)


def parse_port(raw: str) -> int:
    """Parse a TCP port, or return the default if it is blank. Raise ValueError otherwise."""
    entry = raw.strip()
    if not entry:
        return DEFAULT_API_PORT
    if not entry.isdecimal() or not 1 <= int(entry) <= 65535:
        raise ValueError(f"not a port: {raw!r}")
    return int(entry)


def env_file(profile: str | None, directory: Path = PROJECT_DIR) -> Path:
    """The file a profile's settings are in: .env, or .env.<profile> for a named profile such as dev."""
    return directory / (".env" if profile is None else f".env.{profile}")


def default_database_path(profile: str | None) -> Path:
    """bot.db, or bot-<profile>.db for a named profile, so that each profile has its own database."""
    return Path("bot.db" if profile is None else f"bot-{profile}.db")


def read_env(
    profile: str | None, *, environ: Mapping[str, str] = os.environ, directory: Path = PROJECT_DIR
) -> Mapping[str, str]:
    """A profile's settings: the values in its file, where environment variables win.

    A named profile reads only its own file, never .env, so it can't pick up the
    real bot's settings. Its file must exist; .env may be missing, because the
    settings can all come from environment variables.
    """
    path = env_file(profile, directory)
    if profile is not None:
        if not PROFILE_NAME.fullmatch(profile):
            raise SystemExit(
                f"{profile!r} is not a profile name. Use lowercase letters, digits, - and _, such as dev."
            )
        if not path.is_file():
            raise SystemExit(
                f"There is no {path.name} file for the {profile} profile. Copy .env.example to "
                f"{path.name} and fill it in (see docs/Develop.md)."
            )
    values = dotenv_values(path) if path.is_file() else {}
    return ChainMap(dict(environ), {key: value for key, value in values.items() if value is not None})


def check_separate(profile: str, *, database_path: Path, directory: Path = PROJECT_DIR) -> None:
    """Refuse a named profile that uses the database that .env uses.

    A profile may use the same bot (token) and channels as .env, but a shared
    database would mix test prompts, showings and reactions with the real ones.
    """
    default_file = env_file(None, directory)
    if not default_file.is_file():
        return
    defaults = dotenv_values(default_file)
    name = env_file(profile, directory).name
    default_database = Path((defaults.get("DATABASE_PATH") or "").strip() or default_database_path(None))
    if database_path.resolve() == default_database.resolve():
        raise SystemExit(
            f"{name} uses the same database as .env ({default_database}). Remove DATABASE_PATH "
            f"from {name}, so that the {profile} profile uses {default_database_path(profile)}."
        )


def load_settings(
    profile: str | None = None, *, environ: Mapping[str, str] = os.environ, directory: Path = PROJECT_DIR
) -> Settings:
    """Read the settings of a profile: .env by default, or .env.<profile>, such as .env.dev."""
    values = read_env(profile, environ=environ, directory=directory)
    name = env_file(profile, directory).name

    token = values.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit(f"DISCORD_TOKEN is not set. Add the bot's token to the {name} file.")

    try:
        journaling_channel_ids = parse_channel_ids(values.get("JOURNALING_CHANNEL_IDS", ""))
    except ValueError:
        raise SystemExit(
            "JOURNALING_CHANNEL_IDS must list the numeric IDs of the journaling voice channels, "
            "separated by commas."
        ) from None

    admin_ids = values.get("ADMIN_CHANNEL_IDS", "")
    try:
        admin_channel_ids = parse_channel_ids(admin_ids) if admin_ids.strip() else frozenset()
    except ValueError:
        raise SystemExit(
            "ADMIN_CHANNEL_IDS must list the numeric IDs of the admin text channels, one per server, "
            "separated by commas, or be empty."
        ) from None
    if both := journaling_channel_ids & admin_channel_ids:
        raise SystemExit(
            f"Channel {min(both)} is in both JOURNALING_CHANNEL_IDS and ADMIN_CHANNEL_IDS. The admin "
            "channel must be a text channel that only admins can see."
        )

    try:
        api_port = parse_port(values.get("API_PORT", ""))
    except ValueError:
        raise SystemExit("API_PORT must be a port number from 1 to 65535, or empty.") from None

    database_path = Path(values.get("DATABASE_PATH", "").strip() or default_database_path(profile))
    if profile is not None:
        check_separate(profile, database_path=database_path, directory=directory)

    return Settings(
        token=token,
        journaling_channel_ids=journaling_channel_ids,
        admin_channel_ids=admin_channel_ids,
        database_path=database_path,
        api_host=values.get("API_HOST", "").strip() or DEFAULT_API_HOST,
        api_port=api_port,
    )


def build_use_cases(
    *,
    platform: ChatPlatform,
    prompts: PromptRepository,
    showings: PromptShowings,
    reactions: PromptReactions,
    reader: PromptReader,
    journaling_channel_ids: frozenset[int],
    admin_channel_ids: frozenset[int],
    client: JournalingClient | None = None,
    choose: Callable[[Sequence[int]], int] = random.choice,
) -> tuple[DiscordUseCases, ApiUseCases]:
    """Wire the use cases to the driven adapters: commands to the write side, queries to the read side.

    With the Discord client, every submitted prompt, from /addjournalingprompt
    or from the API, also gets a review card in its server's admin channel.
    Tests leave it out, and may pass choose to make the pick of a prompt not random.
    """
    submit_prompt: SubmitPromptUseCase = SubmitPrompt(
        platform=platform, prompts=prompts, journaling_channel_ids=journaling_channel_ids
    )
    if client is not None:
        submit_prompt = PostReviewCards(submit_prompt, client)
    review_prompt = ReviewPrompt(platform=platform, prompts=prompts, admin_channel_ids=admin_channel_ids)
    discord_use_cases = DiscordUseCases(
        show_prompt=ShowPrompt(
            platform=platform,
            prompts=prompts,
            showings=showings,
            journaling_channel_ids=journaling_channel_ids,
            choose=choose,
        ),
        react_to_prompt=ReactToPrompt(
            platform=platform, showings=showings, reactions=reactions, journaling_channel_ids=journaling_channel_ids
        ),
        submit_prompt=submit_prompt,
        review_prompt=review_prompt,
        get_prompt_card=GetPromptCard(reader=reader),
        get_review_card=GetReviewCard(platform=platform, reader=reader, admin_channel_ids=admin_channel_ids),
    )
    api_use_cases = ApiUseCases(
        submit_prompt=submit_prompt,
        review_prompt=review_prompt,
        list_journaling_channels=ListJournalingChannels(
            platform=platform, journaling_channel_ids=journaling_channel_ids
        ),
        list_guild_prompts=ListGuildPrompts(platform=platform, reader=reader, admin_channel_ids=admin_channel_ids),
        list_my_prompts=ListMyPrompts(reader=reader),
    )
    return discord_use_cases, api_use_cases


async def run(settings: Settings) -> None:
    async with AsyncExitStack() as cleanup:
        # The write side creates the tables, so it opens first.
        database = await Database.open(settings.database_path)
        cleanup.push_async_callback(database.close)
        reader = await SqlitePromptReader.open(settings.database_path)
        cleanup.push_async_callback(reader.close)

        client = JournalingClient(
            journaling_channel_ids=settings.journaling_channel_ids,
            admin_channel_ids=settings.admin_channel_ids,
        )
        discord_use_cases, api_use_cases = build_use_cases(
            platform=DiscordChatPlatform(client),
            prompts=SqlAlchemyPromptRepository(database.sessions),
            showings=SqlAlchemyPromptShowings(database.sessions),
            reactions=SqlAlchemyPromptReactions(database.sessions),
            reader=reader,
            journaling_channel_ids=settings.journaling_channel_ids,
            admin_channel_ids=settings.admin_channel_ids,
            client=client,
        )
        client.use_cases = discord_use_cases

        authenticator = DiscordAuthenticator(application_id=lambda: client.application_id)
        cleanup.push_async_callback(authenticator.close)
        app = create_app(api_use_cases, authenticator, is_bot_ready=client.is_ready)
        # log_config=None leaves uvicorn's loggers to the logging set up in main().
        server = uvicorn.Server(uvicorn.Config(app, host=settings.api_host, port=settings.api_port, log_config=None))

        await cleanup.enter_async_context(client)
        await serve(client, settings.token, server)


async def serve(client: discord.Client, token: str, server: uvicorn.Server) -> None:
    """Run the Discord client and the API until either stops, then stop the other.

    Ctrl+C stops the API (uvicorn handles the signal), and so the client. A
    failure, such as a wrong token, is raised once both have stopped.
    """
    bot = asyncio.create_task(client.start(token), name="discord")
    api = asyncio.create_task(server.serve(), name="api")
    try:
        done, _ = await asyncio.wait({bot, api}, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
        if bot in done:
            log.error("The Discord client stopped; stopping the API")
    finally:
        server.should_exit = True
        await client.close()
        await asyncio.gather(bot, api, return_exceptions=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="main.py", description="Run the journaling prompts bot and its API.")
    parser.add_argument(
        "--profile",
        help="read the settings in .env.PROFILE instead of .env, such as dev (see docs/Develop.md)",
    )
    args = parser.parse_args(argv)

    settings = load_settings(args.profile)
    discord.utils.setup_logging()
    log.info("Settings from %s; database %s", env_file(args.profile).name, settings.database_path.resolve())
    try:
        asyncio.run(run(settings))
    except KeyboardInterrupt:
        pass
    except discord.LoginFailure:
        raise SystemExit(
            "Discord refused the token in DISCORD_TOKEN. Copy a new one from the Bot page "
            "of the Discord Developer Portal."
        ) from None
    except discord.PrivilegedIntentsRequired:
        raise SystemExit(
            "Turn on the Server Members Intent on the Bot page of the Discord Developer Portal, "
            "then start the bot again."
        ) from None


if __name__ == "__main__":
    main()
