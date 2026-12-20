# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This is a Discord bot that posts journaling prompts in the text chat of voice channels. Members who join a journaling channel's call get a welcome line in its chat, with a button to a private guide. Members get a random prompt with `/journalingprompt` and like or dislike it; they suggest prompts with `/addjournalingprompt` (or a REST API), and admins approve them from a review card in a private admin channel (or the API). It is written in Python, on the same hexagonal design with CQRS as the discord-knowledge-bot project. Every feature in `docs/Features.md` is built and tested, but the bot has not yet been run against a live Discord server. The specification lives in `docs/`, and you should read it before you design anything:

- `docs/Features.md`: the behaviour the bot must have, the choices made without asking the user (to confirm), and the open questions.
- `docs/Architecture.md`: the hexagonal design with CQRS that you must follow.
- `docs/Technology.md`: the stack (Python, discord.py, FastAPI, uvicorn, httpx, SQLAlchemy, aiosqlite, SQLite, python-dotenv, pytest).
- `docs/API.md`: the REST API, its authentication and errors.
- `docs/Documents.md`: the user docs required. They are written: `README.md` (at the root), `docs/Configure.md` (Discord setup, permissions, the journaling voice channels, the admin channel, `.env`), `docs/Install.md` (run locally), `docs/Deploy.md` (systemd and nginx on Ubuntu 20.04.6), `docs/API.md` and `docs/Develop.md` (the dev profile: `.env.dev`, `bot-dev.db`, seeding, debugging, an optional test bot). Keep them in step when behaviour, settings, routes or permissions change. The invite link in Configure.md encodes the permissions as the integer 19456 (View Channels 1024 + Send Messages 2048 + Embed Links 16384) with the scopes `bot applications.commands`.

## Commands

The project is managed with **uv**. Python 3.14 is pinned in `.python-version`, and `pyproject.toml` requires `>=3.14`.

```sh
uv sync                                    # create .venv and install dependencies
uv run main.py                             # run the bot and the API (needs a .env file; see .env.example)
uv run main.py --profile dev               # run with .env.dev and bot-dev.db (copied from .env.example; docs/Develop.md)
uv run python -m scripts.seed_prompts      # add scripts/prompts.json to each journaling server, approved
uv run pytest                              # run all tests
uv run pytest tests/test_journaling.py     # run one test file
uv run pytest -k "least_shown"             # run tests whose names match
uv add <pkg>                               # add a runtime dependency
uv add --dev <pkg>                         # add a dev-only dependency
```

No linter or formatter is configured. `uvx ruff check --select F,B,E9 --line-length 120 .` passes and is worth keeping clean. Tests call use cases with `asyncio.run`; there is no pytest-asyncio.

## Code layout

```
bot/core/domain/                  prompt.py (Prompt, NewPrompt, PromptStatus, Reaction, Verdict, PromptUsage, clean_text,
                                  least_shown, Prompt.review, TEXT_MAX_LENGTH), errors.py (DomainError types)
bot/core/ports/driving/commands/  journaling.py (ShowPrompt, ReactToPrompt), curation.py (SubmitPrompt, ReviewPrompt)
bot/core/ports/driving/queries/   journaling.py (GetPromptCard, ListJournalingChannels), curation.py (ListGuildPrompts,
                                  ListMyPrompts, GetReviewCard); each with its read models (PromptCard, JournalingChannel,
                                  PromptSummary, ReviewCard)
bot/core/ports/driven/            write side: PromptRepository (add, get, save_review, usage_in), PromptShowings,
                                  PromptReactions; read side: PromptReader; ChatPlatform (channels with ChannelKind
                                  VOICE/TEXT and everyone_can_view, and MemberAccess)
bot/core/use_cases/commands/      one folder per command, implementing its port
bot/core/use_cases/queries/       one folder per query, implementing its port
bot/core/use_cases/access.py      require_journaling_channel, require_viewer, admin_channel, is_admin, require_admin
bot/adapters/driving/discord/     client.py (JournalingClient: intents, command tree, setup_hook, on_ready),
                                  use_cases.py (DiscordUseCases)
bot/adapters/driving/discord/ui/  prompt.py (/journalingprompt, the prompt card, ReactionButton), add_prompt.py
                                  (/addjournalingprompt's card: Draft, CardButton, PromptModal, SentDrafts), review.py
                                  (the review card, ReviewButton, PostReviewCards, check_admin_channels), welcome.py
                                  (WelcomeMessages: the welcome line for members who join a journaling
                                  channel; GuideButton: the private guide behind it),
                                  messages.py (replies; explain() maps every DomainError to text)
bot/adapters/driving/api/         app.py (create_app, routes), auth.py (DiscordAuthenticator), errors.py (describe() maps
                                  every DomainError to a status), schemas.py (pydantic bodies), use_cases.py (ApiUseCases)
bot/adapters/driven/discord/      chat_platform.py (ChatPlatform)
bot/adapters/driven/sqlalchemy/   WRITE side: database.py (engine, create_all), models.py (THE schema), one module per port
bot/adapters/driven/sqlite/       READ side: prompt_reader.py (plain SQL over aiosqlite, PRAGMA query_only)
main.py                           composition root: reads .env or .env.<profile> (read_env, load_settings, check_separate),
                                  build_use_cases() wires both containers, runs client + API
scripts/seed_prompts.py           operator tool (its own composition root): adds scripts/prompts.json (a JSON list of
                                  strings) as approved prompts through the write-side repository, to the server of each
                                  channel in JOURNALING_CHANNEL_IDS or each --channel; skips texts a server already has;
                                  looks up each channel's server and the bot's user ID (recorded as submitter and approver)
                                  in Discord unless --guild-id and --author-id are given; --profile like main.py
tests/                            fakes.py + conftest.py (FakeChatPlatform, FakeStore behind all four storage ports);
                                  discord_fakes.py (FakeVoiceChannel, FakeTextChannel, FakeClient, FakeMessage,
                                  FakeInteraction, connect() wiring the real use cases for UI flow tests:
                                  test_prompt_card.py, test_add_prompt.py, test_review_card.py); use case tests
                                  (test_journaling.py, test_curation.py); real-database tests for each side;
                                  test_round_trip.py; test_api.py (TestClient); test_discord_auth.py (httpx.MockTransport);
                                  test_architecture.py; test_welcome.py; test_settings.py, test_dev_environment.py,
                                  test_seed_prompts.py
```

All ports are async ABCs. A new use case is either a command or a query, and needs a driving port in `ports/driving/commands/` or `ports/driving/queries/`, an implementation in `use_cases/commands/<name>/` or `use_cases/queries/<name>/`, a field in `DiscordUseCases` and/or `ApiUseCases`, wiring in `main.build_use_cases`, and its `DomainError` types in `domain/errors.py` with a message in `ui/messages.explain` and a status in `api/errors.describe` (`tests/test_discord_ui.py` fails if one is missing). Driving adapters import only driving ports, request types, read models and domain types, never use case classes, driven ports or driven adapters; only `main.py` does.

## Architecture

`docs/Architecture.md` has the full design. These are the rules that are easiest to break; `tests/test_architecture.py` checks the first, second and fourth:

- **The core stays pure.** `bot/core/` must not import `discord`, `fastapi`, `starlette`, `httpx`, `uvicorn`, `sqlalchemy`, `aiosqlite` or `sqlite3`. Test use cases with the fakes in `tests/fakes.py`.
- **CQRS, by the user's choice: SQLAlchemy for the write side, plain SQL for the read side.** Commands use only the write ports (`PromptRepository`, `PromptShowings`, `PromptReactions`), implemented with the SQLAlchemy ORM in `adapters/driven/sqlalchemy/`. Queries use only `PromptReader`, implemented with hand-written SQL over aiosqlite in `adapters/driven/sqlite/`, and `ChatPlatform`. Don't use SQLAlchemy in the read side or raw SQL in the write side. `ShowPrompt` needs the per-channel usage counts to pick, so they come from the write side (`PromptRepository.usage_in`, as domain `PromptUsage`), not from the reader.
- **Commands return at most an ID; queries return read models.** `ShowPrompt` returns the prompt's ID (or None) and the UI then asks `GetPromptCard` for the card. Queries never return domain entities and never change anything; the read connection is `PRAGMA query_only`.
- **Driving adapters call the core only through driving ports.** There are two: Discord and the API. They share use case instances, built once in `main.build_use_cases`.
- **The write side owns the schema.** The tables are the models in `adapters/driven/sqlalchemy/models.py`; `Database.open` runs `create_all`, which adds missing tables but never alters existing ones. When you change a table, change the read side's SQL too (`tests/test_sqlite_prompt_reader.py` runs it against the models' tables), and remember that existing databases are not migrated: there is no Alembic yet.
- **One database, two connections.** The SQLAlchemy engine and the reader's aiosqlite connection open the same SQLite file. `database.py` turns on `foreign_keys` and WAL for every write connection. `main.run` opens the write side first, because it creates the tables.
- **Authorization lives in the use cases, authentication in the API adapter.** `auth.py` only turns a Discord OAuth2 token into a user ID (`GET /oauth2/@me`, accepting only tokens for the bot's own application with `identify`, cached 5 minutes by SHA-256 digest). Whether that user may submit (can see the channel) or approve (an admin: can see the server's admin channel, or has Manage Server) is checked in the use case through `ChatPlatform`, via `use_cases/access.py`. A Discord button proves nothing either: `ReactToPrompt` checks the channel and the member again.
- **Discord owns servers, channels, members and permissions.** Ask `ChatPlatform` each time; don't copy them into the database.
- **`main.py` is the composition root.** It is the only place that reads `.env` and chooses the adapters. The `ChatPlatform` needs the client, so `main.py` creates the client first and then sets `client.use_cases`. `serve()` runs the client and uvicorn on one loop and stops the other when one ends.

## Domain rules (from `docs/Features.md`)

- **Journaling channels** are the **voice** channels whose IDs are in `.env` (`JOURNALING_CHANNEL_IDS`), possibly in several servers (the user's "multiple voice channels"). The commands run in a voice channel's text chat; the bot never joins a call. `require_journaling_channel` needs the ID in the list and `ChannelKind.VOICE` (`discord.VoiceChannel` only; stage channels, text channels and threads don't count).
- **Prompts belong to a server** (`guild_id`): every journaling channel of a server draws from the same approved prompts. Each prompt also records the channel it was submitted from (`channel_id`).
- **The pick** (the user's "chosen randomly"): `usage_in(guild_id, channel_id)` returns each approved prompt of the server with how many times it was shown in that channel; `least_shown` keeps those shown the fewest times; `choose` (default `random.choice`, tests pass `min`) picks one; `PromptShowings.record` appends a row to `prompt_showings`. So a channel gets every prompt before any repeats, and a newly approved prompt comes up soon.
- **The prompt card is public** (feature 2 says nothing about privacy, feature 7 asks for a private card): `/journalingprompt` is not deferred, so the card goes out with `response.send_message` publicly and a refusal or `NO_PROMPTS` goes out ephemeral. Features.md lists this for the user to confirm.
- **Reactions:** one per (user, prompt), replaced by a new one (`record_reaction` upserts and retries once on an IntegrityError race). Allowed only if the prompt was shown in the clicked channel (`was_shown_in`, else `PromptNotShown`) and the member can see the channel. The buttons show the prompt's counts ("Like (3)"); `react()` defers, records, redraws the clicked card with `edit_original_response`, then sends the member an ephemeral confirmation. Counts are per prompt, so another card of the same prompt is stale until clicked.
- **Admins** (the user's "admin"): members who can see the server's admin channel, plus members with Manage Server (or Administrator) in the prompt's server (`access.is_admin`, one `member_access` call with the admin channel's ID or None). The admin channel (the user's "a particular text channel") is the first, by ID, of `ADMIN_CHANNEL_IDS` that is a `ChannelKind.TEXT` channel in that server, that the bot can see and `@everyone` can't (`access.admin_channel`; `ChannelInfo.everyone_can_view`). One that `@everyone` can see is ignored, so a permissions mistake can't make every member an admin. The same rule covers the API's review and list routes.
- **Review:** Pending -> approved or rejected, final (`Prompt.review` raises `PromptNotPending`). `save_review` is one `UPDATE ... WHERE status = 'pending'`, so of two admins acting at once the first wins and the second gets `PromptNotPending` with the stored status. The buttons say Approve/Reject (the user said "accept or reject").
- **/addjournalingprompt and the review card** (the user's "a private card with options, Add Prompt, Submit Prompt, Dismiss" and "a message must go to the admin in a particular text channel"): `/addjournalingprompt` (journaling channels only, checked by ID before the card; `SubmitPrompt` checks again with the member's access) answers with an ephemeral card with Add Prompt, Submit Prompt and Dismiss. Add Prompt opens `PromptModal` (one pop-up: Prompt 1-1000, paragraph), prefilled from the card; its submit edits the card (`response.edit_message`). The draft lives in the card's embed description (the placeholder only in a "Still to write" field), read back with `Draft.of(interaction.message)`, so nothing is stored. Submit Prompt (disabled until written) runs `SubmitPrompt`; a refusal leaves the card as it is. `client.sent_drafts` (`SentDrafts`) claims a card's message ID before submitting, so a double click can't submit twice. `build_use_cases(client=...)` wraps `SubmitPrompt` in `PostReviewCards`, for both containers, so API submissions get a card too: it runs `GetReviewCard` (allowed for the submitter and admins) and posts the card in `admin_channel_id`, logging failures, never raising. Approve/Reject run `ReviewPrompt`, then `GetReviewCard` to redraw the card (green or red, "Approved by", no buttons); on `PromptNotPending` (reviewed elsewhere) it redraws and says so. `on_ready` runs `check_admin_channels`, which logs each problem. Nothing about the card is stored; a card of a prompt reviewed through the API keeps its buttons until clicked.
- **The welcome message** (the user's "when the user joins the channel, show them a private message with the information of how they can use the journaling prompt", asked after the first build): `on_voice_state_update` calls `client.welcomes.member_moved` (`ui/welcome.py`), which posts in the channel's chat, for a member who has just joined a journaling channel (`after.channel` in `JOURNALING_CHANNEL_IDS` and a `discord.VoiceChannel`, `before.channel` another channel or None; not bots), a line mentioning them (`allowed_mentions` notifies only them) with a `GuideButton` (`journaling:guide`) whose click sends the guide embed ephemeral; `delete_after=WELCOME_LIFETIME` (5 min). Ephemeral messages need an interaction and a voice join isn't one, so the user chose the public line with a private guide behind a button (after first getting a DM, then asking for it "on the channel itself"). At most once per (server, member) every `WELCOME_COOLDOWN` (24 h), remembered in memory only, claimed before posting so two updates at once post one. `can_post` needs View Channels and Send Messages (`WELCOME_PERMISSIONS`), logs what is missing once per channel, and `on_ready` runs it for each journaling channel; a missing permission doesn't claim. `Forbidden` is logged and stays claimed, another `HTTPException` is logged and released. No use case, nothing stored.
- **Text limit:** 1-1000 characters (`TEXT_MAX_LENGTH`; `clean_text` strips only the ends and keeps line breaks). The database has a matching CHECK constraint.

## discord.py details that matter here

- Every button is a `DynamicItem` (`ReactionButton`: `journaling:react:<prompt_id>:<like|dislike>`; `CardButton`: `journaling:add:<channel_id>:<add|submit|dismiss>`; `ReviewButton`: `journaling:review:<prompt_id>:<approve|reject>`; `GuideButton`: `journaling:guide`), registered with `add_dynamic_items` in `setup_hook`. They work after restarts.
- **Send a view only from the module that handles its buttons.** `ViewStore.add_view` registers the DynamicItem class of every view sent (keyed by template, so another class with the same template would replace the handler), and keeps any view with plain custom-ID buttons in memory forever. That is why `ui/review.py`, not a driven adapter, posts the review card.
- **Modals are keyed by custom ID alone** in discord.py's view store, so `PromptModal` keeps the default random custom ID (a fixed one would mix members' forms). It has `MODAL_TIMEOUT` (1 hour) so unsent forms don't pile up; a form can't be sent after that or after a restart (the card keeps the draft). Its field uses `discord.ui.Label` (discord.py 2.6+), with the text input in `text_input`.
- **Do not call `view.stop()` on these views** after sending them. The view store keeps no fully dynamic view anyway, and `ViewStore.remove_view` can pop the DynamicItems' patterns from the store and break every button.
- discord.py only logs exceptions from a DynamicItem's callback, so each callback catches `Exception` and calls `report_failure`. Slash command errors go through `tree.error`.
- `show_prompt()` doesn't defer (see the public card above); the work fits Discord's 3 seconds. `react()`, `submit()` and `review()` defer the component update and then edit the message with `edit_original_response`.
- `tree.sync()` runs in `setup_hook` on every start; it replaces the bot's global commands, so it is idempotent. Both commands are `guild_only`.
- Intents: `guilds`, `members` and `voice_states` (not privileged: members joining voice channels, for the welcome line). **Members is privileged** and must be turned on in the Developer Portal; without it discord.py raises `PrivilegedIntentsRequired`, which `main.main` turns into a message. `DiscordChatPlatform` uses the member cache and falls back to `fetch_member`. No message intents: the bot never reads messages.
- `JournalingClient` sets `discord.VoiceClient.warn_nacl` and `warn_dave` to False: the bot never joins a call, so the "PyNaCl/davey not installed" warnings are noise.
- Guild permissions: `member.guild_permissions.manage_guild` (True for the owner and Administrators); channel visibility: `channel.permissions_for(member).view_channel` (discord.py's voice-channel override removes only voice permissions when Connect is missing, not View Channel).
- Permissions: interaction replies (both cards, their edits, the confirmations, the guide) need none in the journaling channels; the welcome line needs View Channels and Send Messages there (a bot deletes its own messages without Manage Messages). In the admin channel, which is private, the bot must be added and needs View Channels, Send Messages and Embed Links to post review cards; `check_admin_channels` and `post_review_card` check them.

## API details that matter here

- FastAPI app built by `create_app(use_cases, authenticator, is_bot_ready=client.is_ready)`. Until the client is ready every authenticated route answers 503, because channel and member checks would wrongly refuse. `/health` needs no token.
- Routes: `GET /channels`, `POST /prompts` (201), `GET /prompts/mine`, `GET /guilds/{guild_id}/prompts?status=`, `POST /prompts/{id}/approve`, `POST /prompts/{id}/reject`. The user said "topic"; the API says prompt.
- Snowflakes go out as strings (`schemas.Snowflake`), come in as strings or numbers.
- `DomainError` -> JSON `{"detail", "error"}` via `errors.domain_error_handler`; 401 and 503 come from the `current_user` dependency.
- uvicorn runs with `log_config=None`, so it logs through the logging that `discord.utils.setup_logging()` sets up. Ctrl+C is caught by uvicorn, which ends `server.serve()`; `serve()` then closes the client.
- FastAPI's TestClient needs `httpx2` (a dev dependency); the runtime authenticator uses `httpx`.

## Database schema

Defined in `bot/adapters/driven/sqlalchemy/models.py`, created by `Database.open`:

- `prompts`: `id` INTEGER PK, `guild_id`, `channel_id` (submitted from), `text`, `status` ('pending'/'approved'/'rejected'), `submitted_by`, `submitted_at`, `reviewed_by`, `reviewed_at`. CHECKs on status, text length, and that reviewer and review time are set exactly when not pending. Indexes on (`guild_id`, `status`) and `submitted_by`.
- `prompt_showings`: `id` INTEGER PK, `prompt_id` FK to `prompts`, `channel_id`, `requested_by`, `shown_at`. Append-only: one row each time a prompt is posted. Indexes on (`channel_id`, `prompt_id`) and `prompt_id`.
- `prompt_reactions`: PK (`user_id`, `prompt_id`), FK `prompt_id` to `prompts`, `reaction` ('like'/'dislike'), `reacted_at`. Index on `prompt_id`.

Discord IDs are BIGINT. Every time is UTC from the database's `CURRENT_TIMESTAMP` (set explicitly on update, for `reviewed_at` and `reacted_at`), stored by SQLite as text like `2026-12-18 09:30:00`; the read side parses it with `datetime.fromisoformat` and attaches UTC. Rows are never deleted.

## Configuration and deployment

- Settings come from `.env` (ignored by git): `DISCORD_TOKEN`, `JOURNALING_CHANNEL_IDS` (comma-separated; `main.parse_channel_ids`), and optionally `ADMIN_CHANNEL_IDS` (one per server; empty means no review cards; a journaling channel can't be one), `DATABASE_PATH` (default `bot.db`), `API_HOST` (default `127.0.0.1`) and `API_PORT` (default 8000; `main.parse_port`). `.env.example` documents them. Environment variables win over the file. `.env` is read from the project folder (beside `main.py`); `DATABASE_PATH` is relative to the working directory.
- **Profiles** (the dev environment): `--profile NAME` (main.py and the seed script) reads only `.env.NAME`, never `.env`, and defaults the database to `bot-NAME.db`. There is no separate template: `.env.dev` is copied from `.env.example`. A profile may use the same `DISCORD_TOKEN` and channels as `.env`; `check_separate` refuses only a profile whose resolved database path equals `.env`'s (main.py and the seed script). With a shared token, only one copy may be online at a time; Develop.md says so and offers an optional test bot (own application, test server, `API_PORT=8001`) for running both. `load_settings` takes `environ` and `directory` so tests don't touch `os.environ`; nothing calls `load_dotenv`.
- **Debugging uses `.env.dev`.** VS Code's Python debugger injects an env file into the process (`${workspaceFolder}/.env` by default), and environment variables win over the settings file, so every configuration in `.vscode/launch.json` sets `"envFile": "${workspaceFolder}/.env.dev"` (the bot also gets `--profile dev`), and `.vscode/settings.json` sets `python.envFile` to `.env.dev` and `python.terminal.useEnvFile` to false. There is no launch configuration for the real `.env`; run it with `uv run main.py`. `tests/test_dev_environment.py` checks this.
- API callers send Discord tokens, so the API must only be exposed through HTTPS: Deploy.md puts nginx with certbot in front of `127.0.0.1:8000`.
- The deployment target is **Ubuntu 20.04.6 LTS**. Its system Python is 3.8, so Deploy.md provisions Python 3.14 through uv (`uv python install`), not apt.
