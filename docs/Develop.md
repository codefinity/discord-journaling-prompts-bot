# Develop

The dev profile runs the bot with its own settings, in `.env.dev`, and its own database, `bot-dev.db`. It can use the same bot and the same channels as `.env`. You can try changes, debug, and add or delete test data without touching the real database, `bot.db`. The dev profile never reads `.env`, and never opens the database that `.env` uses.

**Run one copy at a time.** With the token in `.env`, the dev profile goes online as the real bot, with another database. Two copies online with the same token would both answer every member. So stop the real bot, on your computer or on the server, before you start the dev profile, and start the real bot again when you're done. While the dev profile runs, members who use the bot get the prompts in `bot-dev.db`, and their reactions are recorded there. To run both at once, give the dev profile a bot of its own, as in [Use a test bot](#use-a-test-bot).

First follow [Install](Install.md) steps 1 to 3, so that uv, the code and the libraries are in place.

## 1. Create the .env.dev file

Copy `.env.example` to `.env.dev`:

```sh
cp .env.example .env.dev               # macOS or Linux
Copy-Item .env.example .env.dev        # Windows PowerShell
```

Then fill in:

| Setting | What to put |
|---|---|
| `DISCORD_TOKEN` | The bot's token: the same as in `.env`, or a test bot's. |
| `JOURNALING_CHANNEL_IDS` | The journaling voice channels to try, separated by commas: the same as in `.env`, or some of them, or a test server's. |
| `ADMIN_CHANNEL_IDS` | The admin channel, where review cards appear: the same as in `.env`, or a private text channel of your own to keep test cards out of the admins' way (see [Configure](Configure.md#4-create-the-admin-channel)). |
| `DATABASE_PATH` | Leave it commented out. The dev profile then uses `bot-dev.db`. Any file will do except the database that `.env` uses. |
| `API_PORT` | Leave it out, for `8000`. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
JOURNALING_CHANNEL_IDS=123456789012345678,234567890123456789
ADMIN_CHANNEL_IDS=345678901234567890
```

Git ignores `.env.dev`, as it does `.env`, so the token stays on your computer.

The bot and the seed script refuse to use the dev profile if `.env.dev` names the same database as `.env`.

## 2. Add prompts to the dev database

```sh
uv run python -m scripts.seed_prompts --profile dev
```

- This adds the 30 starter prompts in `scripts/prompts.json` to `bot-dev.db`, for the server of each channel in `.env.dev`'s `JOURNALING_CHANNEL_IDS`. They are added approved, with the bot recorded as their submitter and approver.
- Running it again adds only the prompts a server doesn't have yet.
- The bot can be running or stopped.
- To add them to only some servers, such as a test server's, pass a journaling channel of each with `--channel`:

  ```sh
  uv run python -m scripts.seed_prompts --profile dev --channel 111111111111111111
  ```

You can also submit prompts and approve them through the API, as in step 5.

## 3. Run the bot with the dev profile

Stop the real bot first, if it uses the same token. Then:

```sh
uv run main.py --profile dev
```

Its first log line shows which settings and database it uses:

```
[2026-12-18 09:30:00] [INFO    ] __main__: Settings from .env.dev; database C:\...\discord-journaling-prompts-bot\bot-dev.db
```

When it is ready, it logs `Uvicorn running on http://127.0.0.1:8000` for the API, and `Serving journaling channel '<name>' in '<server>'` for each journaling channel in `.env.dev`.

In VS Code, open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)** and press **F5**. You can set breakpoints in the code. Debugging always uses `.env.dev`: the project's VS Code settings load it in place of `.env`, which VS Code would otherwise load. [Install](Install.md#run-it-from-vs-code) explains the setup.

To stop it, press **Ctrl+C** in the terminal, or **Shift+F5** in VS Code. Restart it after you change the code or `.env.dev`.

## 4. Try it in Discord

- Join the call of a journaling voice channel. The bot posts a welcome line in its chat that mentions you, with a **How to journal** button; click it to see the guide, visible only to you. The line deletes itself after 5 minutes. Leave and join again: no second welcome, because a member is welcomed at most once a day per server. To be welcomed again, restart the bot, which forgets whom it welcomed.
- Open the chat of a journaling voice channel (the speech-bubble icon next to its name) and type `/journalingprompt`. The bot posts a prompt card for everyone in the channel. Type it a few more times: the channel gets every prompt once before any comes back.
- Click **Like** or **Dislike** on a card. The count on the button changes, and the bot tells you, privately, what you chose. Click the other button to change your mind. With a second Discord account, check that both reactions are counted.
- Type `/addjournalingprompt`. On the card that appears, click **Add Prompt**, fill in the form and send it, then click **Submit Prompt**. The card turns green, and the review card appears in the admin channel. Click **Approve**: the card turns green, and the prompt is in the dev database's prompts for that server. It is in `bot-dev.db` only; the real bot never posts it.
- Type `/journalingprompt` in a text channel: the bot refuses, privately.

## 5. Try the API

The dev API's documentation is at <http://localhost:8000/docs>, or at the port in `API_PORT`. Get a token as described in [API](API.md#get-a-token-in-your-browser). The token must be issued for the application whose bot token is in `.env.dev`: with the token in `.env`, that is the real bot's application. The redirect you add in the Developer Portal must be the dev API's `/docs` address.

## Start afresh

To empty the dev database, stop the bot and delete `bot-dev.db` and the files beside it:

```sh
rm -f bot-dev.db bot-dev.db-wal bot-dev.db-shm                # macOS or Linux
Remove-Item bot-dev.db* -ErrorAction SilentlyContinue         # Windows PowerShell
```

This forgets every prompt, showing and reaction in the dev database. The real `bot.db` is not touched. The bot creates a new, empty database when it starts; run step 2 again to add the starter prompts.

## Use a test bot

To run the dev profile while the real bot runs, for example once it is deployed, give the dev profile a bot of its own in a test server:

1. **Create a test server.** In Discord, click **+** (**Add a Server**) at the bottom of the server list, then **Create My Own**, and give it a name. Create a voice channel or two for journaling, and a private text channel for the admin channel. You own the server, so you can approve prompts there.
2. **Create the test bot.** In the [Discord Developer Portal](https://discord.com/developers/applications), create a second application, as in [Configure](Configure.md#1-create-the-bot-in-discord) step 1: copy its Application ID, reset and copy its token, and turn on **Server Members Intent**. Invite it to the test server with the link in [Configure](Configure.md#2-invite-the-bot-to-your-server) step 2, using the test application's ID, and add it to the private admin channel.
3. **Change `.env.dev`.** Put in the test bot's token and the test server's channel IDs, and set `API_PORT=8001`, so that the test bot's API and the real bot's can both run on this computer.
4. **Add prompts** with `--channel` and a test server's journaling channel, as in step 2.
5. **API tokens** must be issued for the test application: add `http://localhost:8001/docs` to its redirects, and use its ID in the authorization link.

A test server also lets you try things you wouldn't do to real members, such as hiding a journaling channel from a role to check that its members are refused, or showing the admin channel to `@everyone` to check that the bot ignores it.

## Run the tests

```sh
uv run pytest
```

The tests need neither `.env` nor `.env.dev`. They connect to nothing, and use temporary databases.

## Other profiles

`--profile NAME` reads `.env.NAME`, and uses the database `bot-NAME.db` unless `DATABASE_PATH` says otherwise. So you can have more than one, such as `--profile staging`. Profile names use lowercase letters, digits, `-` and `_`. Every profile must have a database of its own, different from the one `.env` uses.

Without `--profile`, the bot reads `.env`, as on the server.

## Messages

| Message | What to do |
|---|---|
| `There is no .env.dev file for the dev profile. ...` | Do step 1. The file must be in the project folder, beside `main.py`. |
| `.env.dev uses the same database as .env ...` | Remove `DATABASE_PATH` from `.env.dev`. |
| `Journaling channel <ID> in JOURNALING_CHANNEL_IDS is not a voice channel the bot can see` | Check the ID, that it is a voice channel, and that the bot in `.env.dev` is in that channel's server. |
| `Admin channel ...` or `... has no admin channel` | See the admin channel's messages in [Configure](Configure.md#7-check-the-settings). |
| `The bot can't see channel <ID>. ...` (seeding) | The bot in `.env.dev` isn't in the server of that channel. Pass `--channel` with a channel it can see, as in step 2. |
| `Channel <ID> is not a voice channel in a server.` (seeding) | The prompts go to the server of a journaling voice channel. Pass a voice channel's ID. |
| `Name the voice channels in JOURNALING_CHANNEL_IDS in .env.dev, or pass --channel.` (seeding) | Fill in `JOURNALING_CHANNEL_IDS`, or pass `--channel`. |
| `[Errno 10048]` (Windows) or `[Errno 98] ... address already in use` | Another program, or the real bot, uses the API's port. Stop it, or set another `API_PORT` in `.env.dev`. |
| `The bot can't welcome members in journaling channel ...` | Allow the permissions it names for the bot in that channel (**Edit Channel > Permissions**). |
| A copy of the bot logs `Unknown interaction` or that an interaction was already acknowledged | Two copies of the bot run with the same token, and both try to answer every command. Stop one. |
