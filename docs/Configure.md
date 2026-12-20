# Configure

This guide covers everything the bot needs before it can run. You create the bot in Discord, invite it to your server, choose the journaling voice channels, create a channel for the admins, and fill in the `.env` file. Then follow [Install](Install.md) to run the bot on your computer, or [Deploy](Deploy.md) to run it on a server.

## 1. Create the bot in Discord

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in.
2. Click **New Application** and give it a name. Members will see this name on the bot. Click **Create**.
3. On the **General Information** page, copy the **Application ID**. You need it for the invite link in step 2, and for API tokens (see [API](API.md#authentication)).
4. On the **Bot** page, click **Reset Token** and copy the token. This is your `DISCORD_TOKEN`.
   - Discord shows the token only once. If you lose it, reset it again. The old token then stops working.
   - Anyone who has the token can control the bot, so keep it private. Never commit it to git; the project's `.gitignore` already excludes `.env`.
5. On the same page, under **Privileged Gateway Intents**, turn on **Server Members Intent** and click **Save Changes**. The bot needs it to check which channels each member can see, and who is an admin. Leave the other two intents off: the bot never reads messages. (The bot also learns when members join a voice channel, to welcome them; that needs no switch.)

## 2. Invite the bot to your server

You need the **Manage Server** permission on the server.

Open this link, with your Application ID in place of `APPLICATION_ID`:

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot+applications.commands&permissions=19456
```

Choose your server and click **Authorize**. If you will have journaling channels in several servers, open the link once for each server.

The link asks for three permissions (the number 19456 at its end) and the `applications.commands` scope, which lets the bot add `/journalingprompt` and `/addjournalingprompt`:

- **View Channels**, to see the journaling channels and the admin channel.
- **Send Messages**, to post the welcome line in a journaling channel's chat when a member joins its call, and the review cards in the admin channel (step 4).
- **Embed Links**, for the review cards.

The bot needs nothing more. The prompt card, the `/addjournalingprompt` card and the guide behind the welcome line's button are replies to a member's own command or click, which need no permission in the channel. The bot deletes its own welcome lines, which needs no permission either. The bot never joins a call, so it needs no voice permissions. Don't give it **Administrator**.

## 3. Choose the journaling channels

A journaling channel is a **voice channel** where members use the bot. Every voice channel has a text chat beside its call: members open it with the speech-bubble icon (**Open Chat**) next to the channel's name, and type `/journalingprompt` and `/addjournalingprompt` there. They don't have to join the call.

1. In Discord, open **User Settings > Advanced** and turn on **Developer Mode**.
2. Right-click each journaling voice channel and choose **Copy Channel ID**. Together, these IDs make up your `JOURNALING_CHANNEL_IDS`.

Every journaling channel of a server shares that server's prompts. Who can use a channel follows Discord's own permissions: anyone who can see it can get prompts there, react to them and suggest new ones. Who can approve prompts follows them too: the admins, who can see the admin channel (step 4), and members with **Manage Server** (or Administrator) in the server.

Only voice channels count. Stage channels, text channels and threads don't.

When a member joins a journaling channel's call, the bot welcomes them in the channel's chat, at most once a day per server: a line that mentions them, with a **How to journal** button that shows them how to use the bot. The line deletes itself after 5 minutes. If you have turned off **Send Messages** for the bot in a journaling channel, allow it there (**Edit Channel > Permissions**), or nobody is welcomed in that channel.

## 4. Create the admin channel

When a member suggests a prompt with `/addjournalingprompt` (or through the API), its review card appears in the admin channel of the server, with **Approve** and **Reject** buttons. **Whoever can see this channel is an admin**: they may approve or reject the server's prompts, from the card or through the API. Members with **Manage Server** are admins too.

1. Create a **text** channel for the review, such as #prompt-review, and turn on **Private Channel**. When Discord asks whom to add, add your admins' role and the bot (its role has the bot's name).
2. Check that the bot has **View Channels**, **Send Messages** and **Embed Links** there (**Edit Channel > Permissions**). The invite in step 2 gives them for the whole server, but a private channel stays hidden from the bot until you add it.
3. Right-click the channel and choose **Copy Channel ID**. This is your `ADMIN_CHANNEL_IDS`. If you have journaling channels in several servers, create one admin channel in each, and list them all.

To make someone an admin, give them a role that can see the channel. Keep the channel hidden from `@everyone`: the bot ignores an admin channel that `@everyone` can see, and logs why, because every member would be an admin. It checks only `@everyone`: if a role that every member has, such as a "Member" role, can see the channel, all those members are admins.

Without an admin channel, `/addjournalingprompt` still works, but its prompts get no review card: admins review them through the API.

## 5. Fill in the .env file

The bot reads its settings from a file named `.env` in the bot's folder, beside `main.py`. Copy `.env.example` to `.env` and fill in the values:

| Setting | Required | What it is |
|---|---|---|
| `DISCORD_TOKEN` | Yes | The token from step 1. |
| `JOURNALING_CHANNEL_IDS` | Yes | The journaling voice channels' IDs from step 3, separated by commas. One ID is fine. |
| `ADMIN_CHANNEL_IDS` | No | The admin channels' IDs from step 4, one per server, separated by commas. Without it, prompts get no review card. |
| `DATABASE_PATH` | No | Where the bot keeps its SQLite database file. The default is `bot.db` in the folder the bot is started from. The bot creates the file, but the folder must already exist. SQLite also keeps two files beside it while the bot runs, ending in `-wal` and `-shm`. |
| `API_HOST` | No | The address the API listens on. The default, `127.0.0.1`, accepts requests from this computer only. |
| `API_PORT` | No | The API's port. The default is `8000`. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
JOURNALING_CHANNEL_IDS=123456789012345678,234567890123456789
ADMIN_CHANNEL_IDS=345678901234567890
DATABASE_PATH=/opt/journalingbot/bot.db
```

- Keep `.env` private, because it holds the token. On Linux, run `chmod 600 .env`.
- API callers send their Discord tokens, so don't expose the API to a network without HTTPS. Keep `API_HOST=127.0.0.1` and put a reverse proxy with HTTPS in front of it, as in [Deploy](Deploy.md#7-put-the-api-behind-https).
- If a setting is also set as an environment variable, the environment variable wins over `.env`.
- Restart the bot after you change `.env`.
- To try changes with settings and a database of their own, in `.env.dev`, see [Develop](Develop.md).

## 6. Allow API tokens

Submitters and admins call the API with a Discord token issued for the bot's application. To let them get one in their browser, add a redirect under **OAuth2 > Redirects** in the Developer Portal: the API's documentation page, such as `http://localhost:8000/docs`. [API](API.md#get-a-token-in-your-browser) has the steps.

## 7. Check the settings

When the bot starts, it checks the settings and stops if one is wrong:

| Message | What to do |
|---|---|
| `DISCORD_TOKEN is not set. Add the bot's token to the .env file.` | Add the token. Check that the file is named `.env` and is in the bot's folder, beside `main.py`. |
| `JOURNALING_CHANNEL_IDS must list the numeric IDs of the journaling voice channels, separated by commas.` | Paste the channel IDs only: digits, separated by commas, with no quotes. |
| `ADMIN_CHANNEL_IDS must list the numeric IDs of the admin text channels, ...` | Paste the channel IDs only, or leave it empty. |
| `Channel <ID> is in both JOURNALING_CHANNEL_IDS and ADMIN_CHANNEL_IDS. ...` | The admin channel must be another channel: a text channel only admins can see. |
| `API_PORT must be a port number from 1 to 65535, or empty.` | Fix or remove `API_PORT`. |
| `Discord refused the token in DISCORD_TOKEN. ...` | The token is wrong, or it was reset. Copy a new one from the **Bot** page. |
| `Turn on the Server Members Intent ...` | Do step 1.5, then start the bot again. |
| `[Errno 98] ... address already in use` (Linux) or `[Errno 10048]` (Windows) | Another program, or another copy of the bot, uses the API's port. Stop it, or set another `API_PORT`. |

Once the bot is connected, it logs one of these for each journaling channel:

- `Serving journaling channel '<name>' in '<server>'`: that channel is set up.
- `Journaling channel <ID> in JOURNALING_CHANNEL_IDS is not a voice channel the bot can see`: the ID is for a channel that is not a voice channel, or that is in a server the bot isn't in. The other channels still work.

Then it logs one of these for the admin channels:

- `Admins review prompts in '<name>' in '<server>'`: that admin channel is set up.
- `Admin channel <ID> in ADMIN_CHANNEL_IDS is not a text channel the bot can see`: the ID is wrong, or is for a voice channel, or the bot wasn't added to the private channel (step 4.1).
- `Admin channel '<name>' in '<server>' is visible to @everyone, so the bot ignores it`: hide it from `@everyone` (**Edit Channel > Permissions**). The bot checks again at each review, so this takes effect without a restart.
- `The bot can't post review cards: the bot lacks <permissions> in admin channel <ID> ('<name>') in '<server>'`: add the bot's role to that channel with those permissions (**Edit Channel > Permissions**, step 4.2). If the name is `___hidden___`, the bot wasn't added to the private channel at all: Discord tells it the channel exists, but not its name. Until then, each suggestion logs `Prompt <ID> has no review card` and waits for review through the API.
- `'<server>' has more than one admin channel`: the bot uses the one with the lowest ID. Remove the others from `ADMIN_CHANNEL_IDS`.
- `'<server>' has no admin channel`: a server with journaling channels has none in `ADMIN_CHANNEL_IDS`, so its prompts get no review card.

If the bot can't post the welcome line in a journaling channel, it logs `The bot can't welcome members in journaling channel '<name>' in '<server>': give it <permissions> there`. Allow those permissions for the bot in that channel (**Edit Channel > Permissions**). The commands still work meanwhile.

`/journalingprompt` and `/addjournalingprompt` can take a minute to appear in Discord the first time. If they don't, restart your Discord app (Ctrl+R on a computer).

## Fixed settings

These are set in code, in `bot/core/domain/prompt.py`, not in `.env`: the longest prompt (1000 characters).
