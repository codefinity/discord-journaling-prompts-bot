# Features of the bot

## The request

1. The bot is invoked when a user types the command `/journalingprompt`.
2. The bot displays a card with a journaling prompt.
3. The prompt is chosen randomly from the database.
4. The user can click a like or dislike icon on the card.
5. The user's like or dislike is recorded in the database.
6. The bot works for multiple voice channels.
7. The command `/addjournalingprompt` displays a private card with the options "Add Prompt", "Submit Prompt" and "Dismiss".
8. When a user adds a prompt, a message goes to the admins in a particular text channel, where an admin can review it and accept or reject it.
9. When a user joins the channel, show them a private message with the information of how they can use the journaling prompt. (Asked after the first build.)

API:

1. Submit a topic.
2. An admin approves the topic.
3. The topic's submitter and its approver authenticate with their Discord auth token.

## How each feature is built

### 1. /journalingprompt

The command works in the **chat of a journaling channel**: one of the voice channels listed in `.env` (`JOURNALING_CHANNEL_IDS`). Every Discord voice channel has a text chat beside its call, and that is where members type commands. Members don't have to be in the call: anyone who can see the channel can use it. The bot never joins the call.

`/journalingprompt` in any other channel is refused with a message that only the member sees. So are members who can no longer see the channel.

### 2. The prompt card

The bot posts a card in the channel's chat, **for everyone in the channel**: people in a voice channel often journal together, on the same prompt. The card shows:

- the title **✍ Journaling prompt** and the prompt itself;
- **Contributed by**: the member who suggested the prompt, as a mention of their Discord user ID, `<@ID>`, which Discord shows as their name. It never notifies them. The starter prompts added with the seed script name the bot itself;
- **Like** and **Dislike** buttons.

If the server has no approved prompt yet, the member alone is told so, and how to suggest one.

### 3. A random prompt

The prompt is chosen at random among the server's approved prompts. To keep it fair, the bot counts how many times each prompt was posted in that channel, and chooses only among those posted the fewest times. So a channel gets every prompt once before any comes back, and a newly approved prompt comes up soon. The rotation is per channel: two journaling channels of a server go through the prompts independently.

### 4 and 5. Like and dislike

- A click on **Like** or **Dislike** records the member's reaction, with the time.
- The buttons show how many members liked and disliked the prompt, such as **Like (3)**. The card never shows who.
- The member who clicked is told, privately, what they chose: "You liked this prompt. Only you can see this. You can change your mind with the other button."
- A member has at most one reaction to a prompt. Clicking the other button replaces it, and the newest one counts.
- A member can react only to a prompt posted in that channel, and only while they can see the channel.
- A reaction is to the prompt, not to one card: if the same prompt is posted twice, a member's reaction is the same on both cards, and both count it.

### 6. Several voice channels

`JOURNALING_CHANNEL_IDS` lists any number of voice channels, possibly in several servers. The prompts belong to a **server**: every journaling channel of a server draws from the same approved prompts, and a server never gets another server's prompts. Each prompt also records the journaling channel it was suggested from.

### 7. /addjournalingprompt

- `/addjournalingprompt`, in a journaling channel's chat, shows a **card that only the member sees**, with three buttons: **Add Prompt**, **Submit Prompt** and **Dismiss**. In any other channel it is refused.
- **Add Prompt** opens a pop-up form, **Add a journaling prompt**, with one box, **Prompt**: 1 to 1000 characters, line breaks allowed. The form opens with what the card already shows, so the member can change it. Sending it puts the prompt on the card. Nothing is saved yet.
- **Submit Prompt**, once the prompt is written, saves it as **pending**. The card turns green and says: "Thanks! Your prompt was sent for review. Once an admin approves it, members will start to get it from `/journalingprompt`." A second click doesn't submit it twice. If the bot refuses the prompt, it says why, and the card keeps it, to fix and submit again.
- **Dismiss** throws the draft away.
- The draft lives only in the card, so it is lost if the member dismisses the card, or their Discord app reloads, before they submit it. A form must be sent within an hour of opening it, and before the bot restarts; the card keeps the draft either way.

### 8. The review card

- When a prompt is submitted, a **review card** appears in the server's **admin channel**: a text channel only the admins can see, named in `.env` (`ADMIN_CHANNEL_IDS`, one per server). It says "A journaling prompt is waiting for review", and shows the prompt, the channel it was suggested from and who suggested it, with **Approve** and **Reject** buttons.
- **Admins** are the members who can see the admin channel, and the members with **Manage Server** (or Administrator). They are the only ones who may approve or reject, from the card or through the API. The server's owners choose them with the channel's permissions.
- **Approve** adds the prompt to the server's prompts: `/journalingprompt` can post it from then on. **Reject** means it is never posted. The card then turns green or red, says who approved or rejected it, and loses its buttons.
- A review is final. If two admins click at once, the first one counts, and the other is told it was already reviewed.
- A prompt submitted through the API gets a review card too. If it is reviewed through the API, its card keeps its buttons until someone clicks one; the click then shows the review that was made.
- **Safety**: an admin channel that `@everyone` can see is ignored, because its permissions would make every member an admin. Its server then has no review cards, and only members with Manage Server can approve, through the API. The bot logs this when it starts.
- A server without an admin channel gets no review cards: its prompts wait for review through the API.

### 9. The welcome message

When a member **joins the call** of a journaling channel, the bot welcomes them **in the channel's chat**:

- A short line that mentions the member, so they are notified: "Welcome, @member! Click below to see how to get a journaling prompt here.", with a **How to journal** button.
- Clicking the button shows a card **only to them** ("Only you can see this"): **✍ How to use journaling prompts**, with three steps: type `/journalingprompt` in the chat, click **Like** or **Dislike** under the prompt, and type `/addjournalingprompt` to suggest a prompt. Anyone who clicks the button gets the same guide.
- The line deletes itself after **5 minutes**, so the chat doesn't fill with welcomes.

Discord shows a message to one member alone only in reply to that member's own command or click, and joining a call is neither. So the line itself is public, and the guide is private behind the button, as you chose.

- A member is welcomed **at most once a day per server**. Members join and leave calls often, and a dropped connection rejoins by itself, so a welcome at every join would be noise. All the journaling channels of a server share its prompts, so one welcome covers them all. The bot remembers this until it restarts.
- Moving into a journaling channel from another voice channel counts as joining. Muting, deafening or streaming doesn't, nor does leaving.
- Members who are already in the call when the bot starts aren't welcomed, and neither are bots.
- The bot needs **Send Messages** in the journaling channel to post the line. Without it, nobody is welcomed there, and the bot logs what it lacks.

## API

The API is described in [API.md](API.md). The request says "topic"; the bot calls it a prompt, in the API as in Discord.

- **Submit**: anyone who can see a journaling channel can submit a prompt for its server (1 to 1000 characters). It starts **pending**, and gets a review card in the admin channel (feature 8).
- **Approve or reject**: only an admin of the prompt's server may: a member who can see its admin channel, or who has the **Manage Server** permission (or Administrator). Approving adds the prompt to the server's prompts; rejecting means it is never posted. A review is final.
- **Follow**: submitters list their own prompts with their status. Admins list a server's prompts, filtered by status, with how many times each was posted and how many members liked or disliked it.
- **Authentication**: every caller sends `Authorization: Bearer <token>`, where the token is a Discord OAuth2 access token with the `identify` scope, issued for the bot's own application. The bot asks Discord whose token it is. Tokens issued for other applications are refused, so another app holding a member's token can't act in their name.

## Choices made without asking (please confirm)

These were not settled by the request. Each has a sensible default; tell us if you want another.

- **"Works for multiple voice channels"**: the commands work in the text chat of the voice channels listed in `JOURNALING_CHANNEL_IDS`. The bot never joins a call or speaks. Alternatives: text channels too, or reading the prompt aloud in the call (which needs the bot to join it, and audio libraries).
- **The prompt card is public**, for everyone in the channel, because feature 7 asks for a private card and feature 2 doesn't, and people in a voice channel journal together. Alternative: a card only the member sees, as for `/addjournalingprompt`.
- **Prompts are shared by a server**: every journaling channel of a server draws from the same prompts. Alternative: each channel has its own prompts, chosen when they are submitted.
- **"Chosen randomly"**: at random among the prompts posted the fewest times in the channel, so a channel doesn't get the same prompt twice before it has had them all. Alternative: purely random, where repeats can come close together.
- **Counts on the buttons**: the card shows how many members liked and disliked the prompt, never who, and tells the member alone what they chose. Alternative: no counts, so members aren't swayed by them.
- **Changing a reaction** is allowed; the newest one counts.
- **Who is an admin**: the members who can see the admin channel, plus members with Manage Server, so the server's owners are never locked out. The "particular text channel" is one admin channel per server, listed in `.env`. If a server has more than one, the bot uses the one with the lowest ID and logs the others.
- **"Accept or reject"**: the buttons are labelled **Approve** and **Reject**, matching the API's "approved by the admin". A review is final, and Reject asks for no reason.
- **The form is a pop-up**: Discord can't show a text box inside a message. **Add Prompt** keeps its name after the prompt is written, and opens the form again to change it.
- **The welcome is a public line with a private guide behind its button**, as you chose, because Discord can't show a member something privately when they join a call. The line deletes itself after 5 minutes, and notifies only the member it mentions.
- **The welcome is sent at most once a day per server**, remembered until the bot restarts. Alternatives: at every join, once per member ever (which the bot would store in the database), or another interval.
- **The longest prompt is 1000 characters**: a prompt is a question or a short paragraph, and the card stays readable at a glance.
- **Starter prompts**: `scripts/prompts.json` holds 30 prompts written for this bot, which the seed script adds to a server already approved. Replace them with your own if you prefer.

## Open questions

- Should a submitter be told (for example by direct message) when their prompt is approved or rejected?
- Should approved prompts be editable or withdrawable, for example to fix a typo?
- Should members also be able to get a prompt that only they see, for journaling alone?
