# Deploy on Ubuntu 20.04.6 LTS

This guide runs the bot on an Ubuntu 20.04.6 LTS server as a systemd service, with its API behind nginx and HTTPS. The service starts the bot when the server boots, and restarts it if it crashes.

## Before you start

You need:

- The bot set up in Discord, with its token and the IDs of the journaling voice channels and the admin channels. See [Configure](Configure.md), steps 1 to 4.
- An Ubuntu 20.04.6 LTS server that you can reach over SSH with a user that can run `sudo`.
- A domain name for the API, such as `journaling.example.com`, whose DNS points at the server. API callers send their Discord tokens, so the API must use HTTPS, and HTTPS needs a domain.
- Ports 80 and 443 open to the internet, for the API and its certificate. The bot itself only connects out to Discord.

Ubuntu 20.04 comes with Python 3.8, but the bot needs Python 3.14. You will install Python 3.14 with uv, only for the bot's user. Don't install Python with `apt`, and don't change the system's Python.

Run only one copy of the bot with the same token. If the bot is running on your computer, stop it before you start it on the server.

## 1. Install the tools

Install curl, git, nginx and certbot:

```sh
sudo apt update
sudo apt install -y curl git nginx certbot python3-certbot-nginx
```

Install uv into `/usr/local/bin`, so that every user can run it:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
uv --version
```

## 2. Create a user for the bot

```sh
sudo adduser --system --group --home /opt/journalingbot journalingbot
```

The bot runs as the `journalingbot` user, which can't log in. The user's home folder, `/opt/journalingbot`, will hold the code, Python and the database.

## 3. Get the code

Open a shell as the bot's user. Run the rest of the commands in steps 3 to 6 in this shell:

```sh
sudo -u journalingbot -H bash
cd ~
```

If the code is in a git repository that the server can reach, clone it:

```sh
git clone <repository-url> app
```

Otherwise, copy it from your computer:

1. On your computer, in the project folder, pack the code into an archive. Leave out your `.venv`, your `.env` and `.env.dev` files and your databases:

   ```sh
   tar --exclude=.git --exclude=.venv --exclude=.env --exclude=.env.dev --exclude="*.db*" --exclude=__pycache__ --exclude=.pytest_cache -czf ../journalingbot.tar.gz .
   scp ../journalingbot.tar.gz <you>@<server>:/tmp/
   ```

   These commands work in PowerShell on Windows 10 and later, as well as on macOS and Linux.

2. On the server, in the bot user's shell, unpack the archive:

   ```sh
   mkdir app
   tar -xzf /tmp/journalingbot.tar.gz -C app
   ```

## 4. Install Python and the libraries

```sh
cd ~/app
uv python install
uv sync --frozen --no-dev
```

- `uv python install` reads `.python-version` and installs Python 3.14 under `/opt/journalingbot`. It warns that `/opt/journalingbot/.local/bin` is not on your PATH. You can ignore the warning, because the bot runs the Python in `.venv` directly.
- `uv sync` creates `.venv` and installs the exact library versions from `uv.lock`, without the test tools.

## 5. Create the .env file

```sh
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in `DISCORD_TOKEN`, `JOURNALING_CHANNEL_IDS` and `ADMIN_CHANNEL_IDS`, as described in [Configure](Configure.md#5-fill-in-the-env-file).

Also set `DATABASE_PATH=/opt/journalingbot/bot.db`. This keeps the database outside the `app` folder, so it is safe when you replace the code. Leave `API_HOST` and `API_PORT` out: the API then listens on `127.0.0.1:8000`, where only nginx can reach it.

## 6. Try the bot

```sh
.venv/bin/python main.py
```

When the bot logs `Serving journaling channel '<name>' in '<server>'` for each journaling channel, and `Admins review prompts in '<name>' in '<server>'` for each admin channel, type `/journalingprompt` in the chat of a journaling channel in Discord. The bot should answer, visible only to you, that the server has no journaling prompts yet.

Press **Ctrl+C** to stop the bot, then type `exit` to leave the bot user's shell.

To give members prompts from the start, add the starter prompts, as in [Add prompts from a file](#add-prompts-from-a-file). You can do it now or once the bot runs as a service.

## 7. Put the API behind HTTPS

Run steps 7 and 8 as your own user, not in the bot user's shell: the bot's user can't use `sudo`. `whoami` should print your own username, not `journalingbot`.

Create an nginx site that passes requests to the API, with your domain in place of `journaling.example.com`:

```sh
sudo tee /etc/nginx/sites-available/journalingbot > /dev/null <<'EOF'
server {
    listen 80;
    server_name journaling.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # A prompt is at most a few kilobytes.
        client_max_body_size 64k;
    }
}
EOF
sudo ln -s /etc/nginx/sites-available/journalingbot /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

Then get a certificate. Certbot also changes the site to use HTTPS, sends HTTP requests to HTTPS, and renews the certificate by itself:

```sh
sudo certbot --nginx -d journaling.example.com
```

If the server runs the ufw firewall, allow web traffic: `sudo ufw allow 'Nginx Full'`.

Finally, in the Developer Portal under **OAuth2 > Redirects**, add `https://journaling.example.com/docs`, so that members can get API tokens (see [API](API.md#get-a-token-in-your-browser)).

## 8. Run the bot as a service

Create the service file:

```sh
sudo tee /etc/systemd/system/journalingbot.service > /dev/null <<'EOF'
[Unit]
Description=Journaling prompts Discord bot and its API
Wants=network-online.target
After=network-online.target

[Service]
User=journalingbot
Group=journalingbot
WorkingDirectory=/opt/journalingbot/app
ExecStart=/opt/journalingbot/app/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
EOF
```

Start the service, and set it to start at boot:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now journalingbot
systemctl status journalingbot
```

The status should say `active (running)`. Check the API from anywhere:

```sh
curl https://journaling.example.com/health
```

It should answer `{"status":"ok","discord":"connected"}`.

## Everyday tasks

### Read the logs

```sh
journalctl -u journalingbot -f          # follow new lines; Ctrl+C to stop
journalctl -u journalingbot -b          # everything since the server booted
```

### Restart or stop the bot

Restart the bot after you change `.env`:

```sh
sudo systemctl restart journalingbot
sudo systemctl stop journalingbot
```

While the bot is stopped, `/journalingprompt`, `/addjournalingprompt` and the buttons don't answer (Discord shows "The application did not respond"), members joining a journaling channel aren't welcomed, and the API is down (nginx answers `502 Bad Gateway`).

### Update the bot

Open a shell as the bot's user, and get the new code:

```sh
sudo -u journalingbot -H bash
cd ~/app
git pull
```

If you copied the code instead, unpack the new archive over the old files with `tar -xzf /tmp/journalingbot.tar.gz -C ~/app`.

Then, still in the bot user's shell, install any new libraries, leave the shell and restart the service:

```sh
uv sync --frozen --no-dev
exit
sudo systemctl restart journalingbot
```

### Add prompts from a file

`scripts/prompts.json` holds 30 starter prompts. The seed script adds the prompts of a file to the database, already approved, for the server of each journaling channel. Run it as the bot's user, in the `app` folder:

```sh
sudo -u journalingbot -H bash
cd ~/app
.venv/bin/python -m scripts.seed_prompts
exit
```

- It reads `~/app/.env`, like the bot. So it writes to the database in `DATABASE_PATH` (`/opt/journalingbot/bot.db`), and uses `DISCORD_TOKEN` to ask Discord for each channel's server. The bot itself is recorded as the prompts' contributor and approver.
- Run it as the bot's user. If it created `bot.db` as another user, the service couldn't write to it.
- The bot can keep running. The new prompts come up at the next `/journalingprompt`, before any prompt a channel has already had.
- Running it again adds only the prompts whose text their server doesn't have yet. So you can add more prompts to the file later, or put them in a file of your own with the same layout, a JSON list of strings: `.venv/bin/python -m scripts.seed_prompts my-prompts.json`.
- To add them to only some servers, name a journaling channel of each: `--channel <channel ID>`.

### Back up the database

`sqlite3` can copy the database safely while the bot is running:

```sh
sudo apt install -y sqlite3
sudo -u journalingbot sqlite3 /opt/journalingbot/bot.db ".backup '/opt/journalingbot/bot-backup.db'"
```

Copy `bot-backup.db` somewhere off the server. Don't copy `bot.db` by itself while the bot runs: recent changes may still be in `bot.db-wal`.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `systemctl status` shows the service restarting again and again | The bot stops at start-up when a setting is wrong. Find the reason with `journalctl -u journalingbot -n 50`, then see [Check the settings](Configure.md#7-check-the-settings). |
| `systemctl status` shows `status=200/CHDIR` | The service can't enter its `WorkingDirectory`. The code must be in `/opt/journalingbot/app`, as in step 3: the service file's `ProtectHome=yes` hides `/home` from the service. |
| `systemctl status` shows `status=203/EXEC` | The service can't run `.venv/bin/python`. Usually `uv python install` and `uv sync` were run as another user. Delete `.venv` and repeat step 4 in the bot user's shell. |
| The log says `Turn on the Server Members Intent` | Turn it on in the Developer Portal (Configure, step 1.5), then restart the service. |
| The log says `is not a voice channel the bot can see` | One of the IDs in `JOURNALING_CHANNEL_IDS` is wrong, or is for a text channel, stage channel or thread, or the bot isn't in that server. |
| `/journalingprompt` or `/addjournalingprompt` doesn't appear in Discord | The bot was invited without the `applications.commands` scope. Open the invite link from Configure, step 2, again. Then restart your Discord app. |
| The bot answers "This isn't a journaling channel" | The command was used outside the chat of a voice channel in `JOURNALING_CHANNEL_IDS`, or in a thread. |
| No welcome line when a member joins a journaling channel | If the log shows `The bot can't welcome members in journaling channel ...`, allow the permissions it names for the bot in that channel. Otherwise the member was already welcomed in that server in the last 24 hours (since the bot started). |
| No review card in the admin channel after `/addjournalingprompt` | The log says why when the bot starts (see the admin channel's messages in [Configure](Configure.md#7-check-the-settings)): usually the bot wasn't added to the private channel, or `@everyone` can see it. The prompt is saved anyway, and waits for review. |
| The API answers `502 Bad Gateway` | The bot isn't running, or listens on another port than nginx expects. Check `systemctl status journalingbot` and `API_PORT`. |
| The API answers `503` | The bot is still connecting to Discord, which takes a few seconds after a start. If it lasts, the log shows why. |
| The API answers `401` to a fresh token | The token was issued for another application, or without the `identify` scope. Get one with the bot's Application ID as in [API](API.md#get-a-token-in-your-browser). |
| The browser shows `Invalid OAuth2 redirect_uri` when getting a token | Add the exact redirect address to **OAuth2 > Redirects** in the Developer Portal (step 7). |
| `sudo` asks for the password for `journalingbot` | You are still in the bot user's shell. Type `exit`, and run the command again as your own user. |
| `uv: command not found` | uv isn't in `/usr/local/bin`. Repeat step 1. |
