# Journaling prompts bot for Discord

This Discord bot gives the members of a voice channel something to write about. A member types `/journalingprompt` in the channel's chat, and the bot posts a card with a journaling prompt, chosen at random from the server's prompts. Members can like or dislike it. Members suggest new prompts with `/addjournalingprompt`, or through the bot's API, and the server's admins approve them before anyone gets them.

## How it works

1. A member joins a **journaling channel**: one of the voice channels the bot works in. The bot welcomes them in the channel's chat with a **How to journal** button, which shows them, and them alone, how to use it (at most once a day per server).
2. They open the channel's chat. Members who just want a prompt can open it without joining the call.
3. They type **`/journalingprompt`**. The bot posts a card in the chat, for everyone in the channel, with a prompt and who contributed it.
4. The prompt is chosen at random among the server's approved prompts. A channel gets every prompt once before any comes back.
5. Under the prompt are **Like** and **Dislike** buttons, with how many members chose each, never who. The bot records each member's reaction, and tells them privately what they chose. They can change their mind.

The bot works in any number of voice channels, in one server or several. All the journaling channels of a server share its prompts.

## Suggesting and approving prompts

1. In a journaling channel, a member types **`/addjournalingprompt`**. A card appears in the chat, only for them, with **Add Prompt**, **Submit Prompt** and **Dismiss**. **Add Prompt** opens a pop-up form where they write the prompt; the card then shows it. **Submit Prompt** sends it for review.
2. A **review card** appears in the server's **admin channel**, a private text channel that only the admins see. It shows the prompt and who suggested it, with **Approve** and **Reject** buttons.
3. An admin clicks **Approve**, and the prompt becomes one of the server's prompts. **Reject** means it is never posted. The card then says who reviewed it.

The admins are the members who can see the admin channel, and the members with the **Manage Server** permission. The server's owners choose them with the channel's permissions.

The bot also runs a small REST API, for the same steps from other programs (the request called them "topics"; the API calls them prompts). Callers prove who they are with their own Discord login: a Discord OAuth2 access token for the bot's application.

- **Submitters**: anyone who can see a journaling channel can submit prompts for its server (`POST /prompts`) and follow their review (`GET /prompts/mine`). Their prompts get a review card too.
- **Admins** list the server's prompts waiting for review (`GET /guilds/{guild_id}/prompts?status=pending`) and approve or reject them (`POST /prompts/{id}/approve` or `/reject`).

[API](docs/API.md) describes every route and how to get a token. The API also serves interactive documentation at `/docs`.

## Limitations

- The bot works in the text chat of voice channels. It never joins a call or speaks.
- The prompt card is public: everyone who can see the channel sees it. The `/addjournalingprompt` card and the bot's confirmations are private.
- The welcome line in the channel's chat is public (only the guide behind its button is private), and it deletes itself after 5 minutes. Members already in the call when the bot starts aren't welcomed. The bot forgets who it welcomed when it restarts, and a line posted just before a restart isn't deleted.
- When a member reacts, only the card they clicked shows the new counts. An older card of the same prompt shows its counts as they were until someone clicks it.
- A review is final: an approved prompt can't be withdrawn, and a rejected one can't be approved later.
- A submitter isn't told when their prompt is approved or rejected.
- The `/addjournalingprompt` draft lives only in its card: it is lost if the member dismisses the card before submitting. The pop-up form must be sent within an hour of opening it, and before the bot restarts.

## What the bot stores

The bot keeps a small SQLite database with three tables: the prompts and their review, each time a prompt was posted (in which channel, at whose request, and when), and each member's like or dislike. It stores Discord user, server and channel IDs, never names, messages or tokens.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server, choose the journaling voice channels, create the admin channel and fill in the `.env` file.
2. [Install](docs/Install.md): install the bot on your own computer, add the 30 starter prompts, and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server, with the API behind HTTPS.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync                                    # install Python 3.14 if needed, and the dependencies
uv run pytest                              # run the tests (they don't connect to Discord)
uv run main.py                             # run the bot and its API (needs a .env file)
uv run main.py --profile dev               # run with .env.dev and its own database, bot-dev.db
uv run python -m scripts.seed_prompts      # add the starter prompts in scripts/prompts.json, approved
```

[Develop](docs/Develop.md) sets up the dev profile: the bot with its own settings and its own database, so you can try changes and test data without touching the real database.

These documents describe the design:

- [Features](docs/Features.md): what the bot does, the choices made, and the questions still open.
- [Architecture](docs/Architecture.md): the hexagonal design with CQRS that the code follows.
- [Technology](docs/Technology.md): the libraries and tools used.
- [API](docs/API.md): the REST API.
