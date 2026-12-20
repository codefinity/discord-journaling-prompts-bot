"""Adds the prompts in a JSON file to the database, already approved, so /journalingprompt has prompts at once.

    uv run python -m scripts.seed_prompts                         # scripts/prompts.json, every journaling server
    uv run python -m scripts.seed_prompts my-prompts.json
    uv run python -m scripts.seed_prompts --profile dev --channel 123   # only channel 123's server
    uv run python -m scripts.seed_prompts --channel 123 --guild-id 456 --author-id 789   # without asking Discord

This is an operator's tool and, like main.py, a composition root of its own. It
writes through the write side's repository rather than the use cases, because
no member's permission is involved, and approves each prompt with the domain's
own rule (Prompt.review). The prompts are recorded as submitted and approved by
the bot itself (its Discord user ID) unless --author-id says otherwise.

Prompts belong to a server. The script adds them to the server of each
journaling channel in JOURNALING_CHANNEL_IDS, or of each --channel given, and
records them as submitted from that server's channel with the lowest ID. Each
channel's server is looked up in Discord with DISCORD_TOKEN, unless --guild-id
is given. A prompt whose text its server already has is skipped, so running
the script again adds only the new ones.

The settings come from .env, or from .env.<profile> with --profile, as for
main.py. The file is a JSON list of prompts, each a string.
"""

import argparse
import asyncio
import json
from pathlib import Path

import httpx

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.prompt_repository import SqlAlchemyPromptRepository
from bot.adapters.driven.sqlite.prompt_reader import SqlitePromptReader
from bot.core.domain.errors import DomainError
from bot.core.domain.prompt import TEXT_MAX_LENGTH, NewPrompt, Verdict, clean_text
from main import check_separate, default_database_path, env_file, parse_channel_ids, read_env

DEFAULT_FILE = Path(__file__).with_name("prompts.json")
DISCORD_API = "https://discord.com/api/v10"
GUILD_VOICE = 2  # Discord's channel type for a voice channel


class SeedError(Exception):
    """A problem the person running the script has to fix. main() prints it and stops."""


def load_seed_file(path: Path) -> list[str]:
    """Read and check the file. Each prompt is cleaned as if it had been submitted."""
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SeedError(f"Could not read {path}: {error}") from None
    if not isinstance(entries, list) or not all(isinstance(entry, str) for entry in entries):
        raise SeedError(f"{path} must hold a JSON list of prompts, each a string.")

    prompts = []
    for entry in entries:
        try:
            prompts.append(clean_text(entry))
        except DomainError:
            raise SeedError(f"{entry[:60]!r} must be 1 to {TEXT_MAX_LENGTH} characters long.") from None
    if len(set(prompts)) != len(prompts):
        raise SeedError(f"{path} has the same prompt twice.")
    return prompts


async def look_up_in_discord(http: httpx.AsyncClient, token: str, channel_ids: list[int]) -> tuple[dict[int, int], int]:
    """Return each voice channel's server ID, and the bot's own user ID, as Discord knows them."""
    headers = {"Authorization": f"Bot {token}"}
    me = await http.get(f"{DISCORD_API}/users/@me", headers=headers)
    if me.status_code == httpx.codes.UNAUTHORIZED:
        raise SeedError("Discord refused the token in DISCORD_TOKEN.")
    me.raise_for_status()

    guild_of = {}
    for channel_id in channel_ids:
        response = await http.get(f"{DISCORD_API}/channels/{channel_id}", headers=headers)
        if response.status_code in (httpx.codes.FORBIDDEN, httpx.codes.NOT_FOUND):
            raise SeedError(
                f"The bot can't see channel {channel_id}. Check the ID, and that the bot is in its server. "
                "To add the prompts to other servers, pass --channel CHANNEL_ID."
            )
        response.raise_for_status()
        data = response.json()
        if data.get("type") != GUILD_VOICE or data.get("guild_id") is None:
            raise SeedError(f"Channel {channel_id} is not a voice channel in a server.")
        guild_of[channel_id] = int(data["guild_id"])
    return guild_of, int(me.json()["id"])


async def resolve_ids(
    channel_ids: list[int],
    *,
    token: str,
    guild_id: int | None,
    author_id: int | None,
    http: httpx.AsyncClient | None = None,
    settings_file: str = ".env",
) -> tuple[dict[int, int], int]:
    """Each channel's server ID and the author's ID: from the options, or else from Discord."""
    if guild_id is not None and author_id is not None:
        return {channel_id: guild_id for channel_id in channel_ids}, author_id
    if not token:
        raise SeedError(
            "DISCORD_TOKEN is not set, so the channels' servers can't be looked up. "
            f"Add the bot's token to {settings_file}, or pass both --guild-id and --author-id."
        )
    client = http if http is not None else httpx.AsyncClient(timeout=10.0)
    try:
        guild_of, bot_id = await look_up_in_discord(client, token, list(dict.fromkeys(channel_ids)))
    except httpx.HTTPError as error:
        raise SeedError(f"Could not ask Discord: {error}") from None
    finally:
        if http is None:
            await client.aclose()
    if guild_id is not None:
        guild_of = {channel_id: guild_id for channel_id in channel_ids}
    return guild_of, author_id if author_id is not None else bot_id


def channel_per_guild(guild_of: dict[int, int]) -> dict[int, int]:
    """Each server's channel with the lowest ID, which the seeded prompts are recorded as submitted from."""
    channels: dict[int, int] = {}
    for channel_id, guild_id in sorted(guild_of.items()):
        channels.setdefault(guild_id, channel_id)
    return channels


async def seed(database_path: Path, prompts: list[str], *, channels: dict[int, int], author_id: int) -> dict[int, int]:
    """Add each server's prompts that it does not have yet, approved. Return how many were added, by server ID."""
    database = await Database.open(database_path)  # Creates the tables if they don't exist yet.
    try:
        reader = await SqlitePromptReader.open(database_path)
        try:
            repository = SqlAlchemyPromptRepository(database.sessions)
            added = {}
            for guild_id, channel_id in channels.items():
                existing = {prompt.text for prompt in await reader.list_for_guild(guild_id)}
                added[guild_id] = 0
                for text in prompts:
                    if text in existing:
                        continue
                    prompt_id = await repository.add(
                        NewPrompt(guild_id=guild_id, channel_id=channel_id, text=text, submitted_by=author_id)
                    )
                    pending = await repository.get(prompt_id)
                    assert pending is not None
                    await repository.save_review(pending.review(Verdict.APPROVE, author_id))
                    existing.add(text)
                    added[guild_id] += 1
            return added
        finally:
            await reader.close()
    finally:
        await database.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.seed_prompts",
        description="Add the prompts in a JSON file to the database, already approved.",
    )
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT_FILE, help="default: scripts/prompts.json")
    parser.add_argument("--profile", help="read the settings in .env.PROFILE instead of .env, such as dev")
    parser.add_argument(
        "--channel",
        type=int,
        action="append",
        metavar="CHANNEL_ID",
        help="add the prompts to this voice channel's server only (repeat for more); default: JOURNALING_CHANNEL_IDS",
    )
    parser.add_argument("--guild-id", type=int, help="the server of every channel, instead of asking Discord")
    parser.add_argument(
        "--author-id", type=int, help="the Discord user ID to record as submitter and approver, instead of the bot's"
    )
    args = parser.parse_args(argv)

    settings = read_env(args.profile)
    settings_file = env_file(args.profile).name
    token = settings.get("DISCORD_TOKEN", "").strip()
    database_path = Path(settings.get("DATABASE_PATH", "").strip() or default_database_path(args.profile))
    if args.profile is not None:
        check_separate(args.profile, database_path=database_path)
    try:
        journaling_channel_ids = parse_channel_ids(settings.get("JOURNALING_CHANNEL_IDS", ""))
    except ValueError:
        journaling_channel_ids = frozenset()
    channel_ids = args.channel or sorted(journaling_channel_ids)

    try:
        if not channel_ids:
            raise SeedError(f"Name the voice channels in JOURNALING_CHANNEL_IDS in {settings_file}, or pass --channel.")
        prompts = load_seed_file(args.file)
        guild_of, author_id = asyncio.run(
            resolve_ids(
                channel_ids,
                token=token,
                guild_id=args.guild_id,
                author_id=args.author_id,
                settings_file=settings_file,
            )
        )
        channels = channel_per_guild(guild_of)
        added = asyncio.run(seed(database_path, prompts, channels=channels, author_id=author_id))
    except SeedError as error:
        raise SystemExit(str(error)) from None

    for guild_id, new in added.items():
        print(f"Server {guild_id}: added {new} prompt(s); {len(prompts) - new} were already there.")
    print(f"Database: {database_path.resolve()}")
    for channel_id in channel_ids:
        if channel_id not in journaling_channel_ids:
            print(
                f"Note: channel {channel_id} is not in JOURNALING_CHANNEL_IDS, so /journalingprompt won't work "
                f"there until you add it to {settings_file} and restart the bot."
            )


if __name__ == "__main__":
    main()
