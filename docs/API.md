# API

The bot serves a REST API for submitting journaling prompts and approving them, as members and admins also do in Discord with `/addjournalingprompt` and the review cards. (The request calls them "topics"; the API calls them prompts.) It runs in the same process as the bot, at `http://127.0.0.1:8000` unless `API_HOST` and `API_PORT` say otherwise (see [Configure](Configure.md#5-fill-in-the-env-file)). Interactive documentation, where you can try every route, is at `/docs`.

## Who can do what

| Caller | Can |
|---|---|
| Anyone with a valid token | List the journaling channels they can see. List their own submissions. |
| A member who can see a journaling channel | Submit prompts for its server. |
| An **admin** of a server: a member who can see its admin channel (`ADMIN_CHANNEL_IDS`), or who has **Manage Server** (or Administrator) | List the server's prompts, and approve or reject them. |

Members get a prompt from `/journalingprompt` only once it is approved. An admin channel that `@everyone` can see makes no one an admin.

## Authentication

Every route except `/health` needs a Discord OAuth2 access token, sent as:

```
Authorization: Bearer <access token>
```

The token must:

- belong to the member making the call: the bot asks Discord whose token it is;
- have the `identify` scope;
- be issued for **the bot's own application**. A token issued for another application is refused, so that application can't act in the member's name.

The bot remembers a token Discord accepted for 5 minutes, so a revoked token can keep working for up to 5 minutes. The bot never stores tokens.

### Get a token in your browser

This uses Discord's implicit grant, and needs no code.

1. In the [Discord Developer Portal](https://discord.com/developers/applications), open the bot's application, go to **OAuth2**, and under **Redirects** add the address of the API's documentation page, for example `http://localhost:8000/docs`, or `https://journaling.example.com/docs` once deployed. Click **Save Changes**.
2. Open this link, with the bot's **Application ID** in place of `APPLICATION_ID`, and your redirect address, URL-encoded, in place of the one shown:

   ```
   https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&response_type=token&scope=identify&redirect_uri=http%3A%2F%2Flocalhost%3A8000%2Fdocs
   ```

3. Click **Authorize**. Discord sends you back to the documentation page with the token in the address bar:

   ```
   http://localhost:8000/docs#token_type=Bearer&access_token=AbCdEf123...&expires_in=604800&scope=identify
   ```

   Copy the value after `access_token=`, up to the next `&`. It is valid for 7 days (`expires_in` is in seconds).
4. On the documentation page, click **Authorize**, paste the token, and click **Authorize** again. You can now try the routes.

Treat the token like a password: anyone who has it can act as you in this API for 7 days.

### Get a token from your own app

An app (a website, a script) can use Discord's [authorization code grant](https://discord.com/developers/docs/topics/oauth2#authorization-code-grant) with the scope `identify` and the bot application's client ID and secret, and send the access token it gets. The client secret is under **OAuth2** in the Developer Portal; keep it on your server, never in a browser or a public repository.

## Routes

Discord IDs (users, servers, channels) are sent as **strings**, as Discord's own API does: they are too large for JavaScript numbers. You may send them as strings or numbers. Prompt IDs are small integers. Times are UTC, in ISO 8601.

### GET /health

Whether the API is up and the bot connected to Discord. Needs no token.

```json
{"status": "ok", "discord": "connected"}
```

`discord` is `connecting` while the bot starts. Every other route answers `503` until then.

### GET /channels

The journaling channels you can see, in every server, sorted by name. Use one's `id` to submit a prompt, and its `guild_id` to list the server's prompts.

```json
[{"id": "123456789012345678", "guild_id": "987654321098765432", "name": "Journaling Lounge"}]
```

### POST /prompts

Submit a prompt for the server of a journaling channel. It starts pending, and its review card appears in the server's admin channel, as for `/addjournalingprompt` (if the server has one).

```sh
curl -X POST http://localhost:8000/prompts \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"channel_id": "123456789012345678", "text": "What would you do this week if you were not afraid of looking foolish?"}'
```

| Field | Rules |
|---|---|
| `channel_id` | A journaling channel you can see. The prompt is for that channel's server, and records that it came from this channel. |
| `text` | 1 to 1000 characters, once blank space at the start and end is removed. Line breaks and Discord Markdown (`**bold**`, lists) are kept. |

Answers `201 Created`:

```json
{"id": 42, "status": "pending"}
```

### GET /prompts/mine

The prompts you submitted, in every server, oldest first, with their review and how members took them.

```json
[
  {
    "id": 42,
    "guild_id": "987654321098765432",
    "channel_id": "123456789012345678",
    "text": "What would you do this week if you were not afraid of looking foolish?",
    "status": "approved",
    "submitted_by": "111111111111111111",
    "submitted_at": "2026-12-18T09:30:00Z",
    "reviewed_by": "222222222222222222",
    "reviewed_at": "2026-12-18T10:05:00Z",
    "times_shown": 3,
    "likes": 5,
    "dislikes": 1
  }
]
```

`status` is `pending`, `approved` or `rejected`. `times_shown` is how many times `/journalingprompt` posted the prompt, in all the server's journaling channels. `likes` and `dislikes` count members: each member has at most one reaction to a prompt.

### GET /guilds/{guild_id}/prompts

**Admins only.** A server's prompts, oldest first, in the same form as `/prompts/mine`. Add `?status=pending` for the ones waiting for review (or `approved`, `rejected`).

```sh
curl "http://localhost:8000/guilds/987654321098765432/prompts?status=pending" -H "Authorization: Bearer $TOKEN"
```

The server's ID is the `guild_id` from `/channels`. In Discord, with Developer Mode on, you can also right-click the server's icon and choose **Copy Server ID**.

### POST /prompts/{id}/approve

**Admins only.** Approve a pending prompt: `/journalingprompt` can post it in the server's journaling channels from then on. Its review card in Discord keeps its buttons until an admin clicks one, which then shows this review. Answers:

```json
{"id": 42, "status": "approved"}
```

### POST /prompts/{id}/reject

**Admins only.** Reject a pending prompt: it is never posted. Answers `{"id": 42, "status": "rejected"}`.

A review is final: approving or rejecting a prompt that has already been reviewed answers `409`.

## Errors

Refusals have this body:

```json
{"detail": "Only admins of the server can review and list its prompts: members who can see its admin channel, or who have the Manage Server permission.", "error": "NotAnAdmin"}
```

| Status | `error` | When |
|---|---|---|
| 401 | | No token, or a token Discord doesn't accept for this bot (expired, revoked, no `identify` scope, or another application's). |
| 403 | `CannotViewChannel` | You submitted from a channel you can't see, or in a server you're not in. |
| 403 | `NotAnAdmin` | You reviewed or listed prompts of a server where you aren't an admin. |
| 404 | `NotAJournalingChannel` | The channel isn't in `JOURNALING_CHANNEL_IDS`, isn't a voice channel, or the bot can't see it. |
| 404 | `PromptNotFound` | No prompt has that ID. |
| 409 | `PromptNotPending` | The prompt has already been approved or rejected. |
| 422 | `InvalidPromptText` | The text is blank or longer than 1000 characters. |
| 422 | | The request is malformed, such as a missing field or an unknown status. FastAPI describes the problem in `detail`. |
| 503 | | The bot is still connecting to Discord, or Discord couldn't check your token. Try again in a few seconds (`Retry-After`). |
