# Install

This guide installs the bot on your own computer and runs it there, to try it out or to work on it. To keep the bot running day and night on a server, follow [Deploy](Deploy.md) instead.

## What you need

- A computer running Windows, macOS or Linux, with an internet connection.
- The bot set up in Discord, as described in [Configure](Configure.md), steps 1 to 4.
- [uv](https://docs.astral.sh/uv/), which installs Python 3.14 and the bot's libraries. You don't need to install Python yourself.

## 1. Install uv

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

On macOS or Linux:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Open a new terminal, then check that uv works:

```sh
uv --version
```

## 2. Get the code

Clone the repository, or copy the project folder to your computer, and open a terminal in that folder:

```sh
git clone <repository-url> discord-journaling-prompts-bot
cd discord-journaling-prompts-bot
```

## 3. Install Python and the libraries

```sh
uv sync
```

This command:

- downloads Python 3.14 if your computer doesn't have it;
- creates a `.venv` folder in the project;
- installs discord.py, FastAPI, uvicorn, SQLAlchemy, aiosqlite, httpx, python-dotenv, and the test tools into that folder.

To install only what the bot needs to run, without the test tools, use `uv sync --no-dev`.

## 4. Create the .env file

Copy `.env.example` to `.env`:

```sh
cp .env.example .env               # macOS or Linux
Copy-Item .env.example .env        # Windows PowerShell
```

Then fill in the values, as described in [Configure](Configure.md#5-fill-in-the-env-file).

## 5. Add the starter prompts (optional)

`scripts/prompts.json` holds 30 journaling prompts. To add them to the database, already approved, for the server of every channel in `JOURNALING_CHANNEL_IDS`:

```sh
uv run python -m scripts.seed_prompts
```

- The script asks Discord for each channel's server with `DISCORD_TOKEN`, and records the bot itself as the prompts' submitter and approver. Without a token, pass the server's ID and a Discord user ID instead: `--channel <channel ID> --guild-id <server ID> --author-id <user ID>`.
- Running it again adds only prompts whose text a server doesn't have yet, so you can add more to the file later, or use a file of your own with the same layout (a JSON list of strings): `uv run python -m scripts.seed_prompts my-prompts.json`.
- To add them to only some servers, name a journaling channel of each with `--channel <channel ID>` (repeat it for more).

It prints how many prompts it added to each server.

## 6. Run the bot

```sh
uv run main.py
```

The bot logs its progress in the terminal. When it is ready, it logs `Uvicorn running on http://127.0.0.1:8000` for the API, and `Serving journaling channel '<name>' in '<server>'` for each journaling channel.

To check that it works:

1. In Discord, join the call of a journaling voice channel. The bot posts a welcome line in the channel's chat that mentions you, with a **How to journal** button. Click it: the guide appears, visible only to you.
2. Open the channel's chat: click the speech-bubble icon (**Open Chat**) next to its name.
3. Type `/journalingprompt`. If you added the starter prompts, the bot posts a card with a prompt for everyone in the channel. Click **Like**: the button now reads **Like (1)**, and the bot tells you, privately, that you liked it. Without prompts, the bot tells you, privately, that the server has none yet.
4. Type `/addjournalingprompt`. On the card, which only you see, click **Add Prompt**, write a prompt in the form and send it, then click **Submit Prompt**. Its review card appears in the admin channel: click **Approve**. To approve, you must be an admin: able to see the admin channel, or with Manage Server in that server. You can also do this through the API: open <http://127.0.0.1:8000/docs>, get a token as described in [API](API.md#get-a-token-in-your-browser), and use `POST /prompts`, then `POST /prompts/{id}/approve`.
5. Type `/journalingprompt` again. Your prompt is now one of those the bot chooses from; a prompt the channel has never had comes before any it has had.

The bot creates its database, `bot.db`, in the project folder, unless `DATABASE_PATH` says otherwise.

To stop the bot, press **Ctrl+C**. This stops the API too.

Run only one copy of the bot with the same token. Two copies would both answer every member. So stop the copy on your computer before you start one on a server. To try changes without touching the real database, use the dev profile, as in [Develop](Develop.md).

### Run it from VS Code

You can also run the bot in VS Code's debugger, to stop at breakpoints. The debugger always uses the dev profile: the settings in `.env.dev` and the database `bot-dev.db`, never `.env` and `bot.db`. So first create `.env.dev`, as in [Develop](Develop.md#1-create-the-envdev-file).

1. Install the **Python** extension (it adds the Python Debugger).
2. Run `uv sync` once, so that the `.venv` folder exists.
3. Open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)**, and press **F5**.

The bot runs with the Python in `.venv`, in the project folder, as `uv run main.py --profile dev` would. To stop it, press **Shift+F5**. **Run tests** runs pytest in the debugger the same way. To run the real bot, with `.env`, use `uv run main.py` in a terminal.

VS Code's Python debugger puts the variables of an env file into the program's environment, and environment variables win over the bot's settings file. By default that file is `.env`, so the project's `.vscode/launch.json` and `.vscode/settings.json` name `.env.dev` instead (`envFile` and `python.envFile`). Keep them that way, or the debugger would give the dev profile the values in `.env`.

## Run the tests

```sh
uv run pytest
```

The tests don't connect to Discord and don't need a `.env` file. The database tests use temporary SQLite files.

## Update the bot

Get the new code, then install any new libraries and start the bot again:

```sh
git pull
uv sync
uv run main.py
```

The bot adds any new table to an existing database when it starts. It doesn't change tables that already exist.
