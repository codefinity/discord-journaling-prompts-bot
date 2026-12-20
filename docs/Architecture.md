# Architecture to be followed

## Hexagonal Architecture

The core holds the business logic and defines ports (interfaces) for everything it needs from outside. Adapters connect the core to the outside world:

```
Discord ──┐                                   ┌── Discord (channels, members, permissions)
          ├─> Driving adapters -> Core -> Driven adapters ─┤
REST API ─┘                                   ├── Write side: SQLAlchemy ─┐
                                              └── Read side: plain SQL ───┴─ one SQLite database
```

The core never imports `discord`, `fastapi`, `starlette`, `httpx`, `uvicorn`, `sqlalchemy`, `aiosqlite` or `sqlite3`. `tests/test_architecture.py` checks this.

## Driving Adapters

There are two, and both call the core only through driving ports. They never import use case classes or driven adapters; only `main.py` does.

### Discord (`adapters/driving/discord/`)

- Event handlers (`client.py`):
  - The bot starts (`setup_hook`): register the buttons' handlers, and the two slash commands with Discord.
  - The bot connects (`on_ready`): log which journaling channels it can see, and what keeps an admin channel from working.
  - A member joins, leaves or moves between voice channels (`on_voice_state_update`): post the welcome line for a member who has just joined a journaling channel.
- UI (`ui/`): `/journalingprompt`, the prompt card and its Like and Dislike buttons (`ui/prompt.py`); `/addjournalingprompt`, its private card and its pop-up form (`ui/add_prompt.py`); the review card in each admin channel, with its Approve and Reject buttons (`ui/review.py`); the welcome line for members who join a journaling channel, with its How to journal button (`ui/welcome.py`); and the replies and refusal messages (`ui/messages.py`). Like the event handlers, the UI calls the core only through driving ports.

The journaling channels are voice channels, and the commands run in their text chat. A slash command's reply needs no permission in the channel, so the bot posts the prompt card as the reply to `/journalingprompt`. It doesn't defer the reply, so that the card can be public while a refusal is private (a deferred reply's first message takes the defer's visibility).

**The welcome.** Joining a call is not an interaction, so the bot can't answer it with a message one member alone sees. It posts a public line in the channel's chat that mentions the member, with a **How to journal** button (`GuideButton`, a DynamicItem, `journaling:guide`); the click is an interaction, so the guide it shows is ephemeral. The line deletes itself after 5 minutes. `WelcomeMessages` (on the client) welcomes each member at most once a day per server, and remembers when in memory only. It calls no use case: the guide is the same for everyone, and joining the call shows the member can see the channel.

Every button is a `DynamicItem` whose custom ID carries what it acts on (`journaling:react:<prompt_id>:<like|dislike>`, `journaling:add:<channel_id>:<add|submit|dismiss>`, `journaling:review:<prompt_id>:<approve|reject>`, `journaling:guide`), registered in `setup_hook`, so buttons keep working after a restart.

**The /addjournalingprompt card** is an ephemeral message that holds the draft itself, as its embed's description: nothing is stored until Submit Prompt runs `SubmitPrompt`. Add Prompt opens the form, a pop-up (modal), filled from the card; sending the form edits the card. Discord can't show a text box inside a message, so the typing happens in the pop-up. discord.py keeps a modal in memory under a random custom ID, for an hour; it is not a DynamicItem, so a form open across a restart can't be sent. `SentDrafts` (on the client) remembers which cards were submitted, so a second click doesn't submit twice.

**The review card.** Every submitted prompt, from `/addjournalingprompt` or from the API, gets a review card in the admin channel of its server. The card is Discord's business, so the core's `SubmitPrompt` doesn't post it: `main.py` wraps it in `PostReviewCards` (`ui/review.py`), a `SubmitPromptUseCase` that submits, then asks `GetReviewCard` for the card and where it goes, and posts it. Both containers get the wrapped use case. A failure to post is logged, never raised: the prompt is saved either way. After a click on Approve or Reject, the UI runs `ReviewPrompt`, then `GetReviewCard` to redraw the card with the review. The card is posted by the module that handles its buttons, because discord.py registers the DynamicItem class of every view it sends, and would keep in memory a view sent with plain buttons.

### REST API (`adapters/driving/api/`)

FastAPI, served by uvicorn in the same process and event loop as the Discord client.

- `auth.py` finds out who is calling from their Discord OAuth2 access token, by asking Discord (`GET /oauth2/@me`). It accepts only tokens issued for the bot's own application with the `identify` scope, and keeps the answer for 5 minutes. This is authentication only: it yields a Discord user ID.
- `app.py` holds the routes. Each one turns the request into a driving port's request type, with the caller's user ID as `actor_id`.
- `errors.py` turns each `DomainError` into an HTTP status and message.

Authorization is not decided here: whether the caller may submit from a channel or approve a prompt is checked by the use cases, through the `ChatPlatform` port.

## Core

- `domain/`: the prompt (`Prompt`, `NewPrompt`), its status, reactions and verdicts, the rule for its text (`clean_text`), its review (`Prompt.review`, which refuses a second review), and the fair random pick (`least_shown`, `PromptUsage`). `errors.py` holds the `DomainError` types.
- `ports/`: the interfaces the core defines. Every method is async (`async def`), because discord.py and FastAPI run on asyncio and a blocking call would stall everything else.
  - `driving/`: what the core offers to driving adapters. One port per use case with its request type, split into commands and queries.
    - `commands/`: `journaling.py` (ShowPrompt, ReactToPrompt) and `curation.py` (SubmitPrompt, ReviewPrompt).
    - `queries/`: `journaling.py` (GetPromptCard, ListJournalingChannels) and `curation.py` (ListGuildPrompts, ListMyPrompts, GetReviewCard), with their read models.
  - `driven/`: what the core needs from outside.
    - Write side: `PromptRepository` (prompts, their review, and how often each was posted in a channel), `PromptShowings` (each time a prompt was posted), `PromptReactions` (likes and dislikes).
    - Read side: `PromptReader`, which returns read models.
    - `ChatPlatform`: Discord's channels (voice or text, and whether `@everyone` can see each), and what a member may do there (see the channel, manage the server).
- `use_cases/`: one folder per use case, split like the driving ports. `access.py` holds the checks they share: is this a journaling voice channel, can the member see it, which is the server's admin channel, is the member an admin.

## Commands and Queries (CQRS)

Use cases that change something (commands) are kept apart from use cases that only read (queries), and so are their two sides of the database:

| | Commands | Queries |
|---|---|---|
| Driving ports | `ports/driving/commands/` | `ports/driving/queries/` |
| Driven ports | `PromptRepository`, `PromptShowings`, `PromptReactions` | `PromptReader` |
| Adapter | `adapters/driven/sqlalchemy/`: SQLAlchemy ORM, async | `adapters/driven/sqlite/`: plain SQL with aiosqlite |
| Works with | domain entities (`Prompt`, `PromptUsage`) | read models (frozen dataclasses defined with the query ports) |

- **Commands** change the database through the write side and return at most what the caller needs to reply: `SubmitPrompt` the new prompt's ID, `ShowPrompt` the ID of the prompt to post (or None). The caller then asks a query for anything it displays: after `ShowPrompt` and `ReactToPrompt`, the Discord UI runs `GetPromptCard` to draw the card; after `SubmitPrompt` and `ReviewPrompt`, it runs `GetReviewCard`.
- **Queries** never change anything. They read through `PromptReader` or ask Discord, and return read models, never domain entities. The read side's connection is opened with `PRAGMA query_only`, so SQLite itself refuses a write from it.
- Commands never use `PromptReader`, and queries never use the write side's ports. `tests/test_architecture.py` checks both.
- Both sides use **one database**. There is no separate read database, no events and no command bus: the read side's SQL reads the tables the write side keeps, and the `DiscordUseCases` and `ApiUseCases` containers given to the driving adapters play the part of a bus.
- **The write side owns the schema.** The tables are the SQLAlchemy models in `adapters/driven/sqlalchemy/models.py`; `Database.open` creates any that are missing at start-up. The read side's SQL in `adapters/driven/sqlite/prompt_reader.py` must follow them. `tests/test_sqlite_prompt_reader.py` runs that SQL against tables the write side created.

## Rules that live in the core

- `/journalingprompt` works only in a journaling channel: a voice channel in `JOURNALING_CHANNEL_IDS` that the bot can see (`access.require_journaling_channel`), and only for a member who can see it (`access.require_viewer`).
- `ShowPrompt` asks the write side how many times each approved prompt of the server was posted in the channel (`PromptRepository.usage_in`), keeps those posted the fewest times (`least_shown`), picks one at random (`choose`, `random.choice` unless a test passes another), and records the showing.
- Only approved prompts are posted, and only in their own server.
- A member reacts only to a prompt posted in that channel (`PromptShowings.was_shown_in`), and has at most one reaction to it, which a new one replaces.
- Anyone who can see a journaling channel may submit a prompt for its server. Only an admin of the prompt's server may review it or list the server's prompts: a member who can see the server's admin channel, or who has Manage Server (`access.is_admin`).
- A server's admin channel is the first, by ID, of `ADMIN_CHANNEL_IDS` that is a text channel in that server, that the bot can see and `@everyone` can't (`access.admin_channel`). One that `@everyone` can see is ignored, so a mistake in its permissions can't make every member an admin.
- The review card is shown to the prompt's submitter, to post it, and to admins; anyone else is told there is no such prompt (`GetReviewCard`).
- A review is final. If two admins review at once, the first wins: `save_review` only changes a prompt that is still pending, in one `UPDATE`.

A button or an API route alone proves nothing: every check runs in the use case.

## Driven Adapters

- Discord adapter (`adapters/driven/discord/`): implements `ChatPlatform` with discord.py. It is kept apart from the event handlers in `adapters/driving/discord/`, even though both use discord.py.
- SQLAlchemy adapter (`adapters/driven/sqlalchemy/`): the write side. `database.py` opens the async engine (SQLite through aiosqlite, with foreign keys and write-ahead logging on), `models.py` is the schema, and one module per write port.
- SQLite adapter (`adapters/driven/sqlite/`): the read side, plain SQL with aiosqlite.

To move to Postgres: point the SQLAlchemy engine at Postgres (the models already compile for it), and add a read-side adapter for Postgres with the same SQL. The core does not change.

## Composition Root

`main.py` reads `.env`, opens the database (write side first, because it creates the tables), builds the adapters, passes them to the use cases (`build_use_cases`, which also wraps `SubmitPrompt` in the Discord UI's `PostReviewCards`), and runs the Discord client and the API together until either stops. It is the only file that knows which adapters are in use. `scripts/seed_prompts.py`, an operator's tool, is a composition root of its own.

## Data Ownership

Discord owns servers, channels, members, roles and permissions. The bot asks Discord each time instead of keeping a copy, which would go out of date. The database stores only what Discord does not know:

- each prompt, the server it belongs to and the channel it was suggested from, who submitted it and when, and its review (status, approver, when);
- each time a prompt was posted: in which channel, at whose request, and when;
- each member's reaction to each prompt, and when.

Rows are never deleted.

## Folder Layout

```
bot/
  core/
    domain/            # prompt.py (entity, rules), errors.py
    ports/
      driving/
        commands/      # journaling.py, curation.py
        queries/       # journaling.py, curation.py (with the read models)
      driven/          # write side, read side, ChatPlatform
    use_cases/         # access.py, shared checks
      commands/        # one folder per command
      queries/         # one folder per query
  adapters/
    driving/
      discord/         # client.py, use_cases.py (DiscordUseCases)
        ui/            # prompt.py, add_prompt.py, review.py, welcome.py, messages.py
      api/             # app.py, auth.py, errors.py, schemas.py, use_cases.py (ApiUseCases)
    driven/
      discord/         # ChatPlatform implementation
      sqlalchemy/      # write side: database.py, models.py (schema), repositories
      sqlite/          # read side: prompt_reader.py (plain SQL)
scripts/               # seed_prompts.py, prompts.json
main.py                # composition root
```

## Database

SQLite. Postgres later, as above.
