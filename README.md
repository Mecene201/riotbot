# RiotBot

A minimal Discord bot starter with `/snipe`, `/esnipe`, `/status`, `/balance`, `/daily`, `/rps`, `/blackjack`, `/store`, `/buy`, `/inventory`, `/rob`, `/stab`, `/shoot`, `/dildofy`, `/spray`, `/bangflag`, and `/onesie` slash commands. The bot tracks balances, lets you retrieve recent deleted/edited messages, provides admin presence controls, and includes a small market with robberies and defenses.

## Setup
1. Create and activate a virtual environment (recommended).
2. Install dependencies: `pip install -r requirements.txt`.
3. Copy `.env` and set `DISCORD_TOKEN` to your bot token.
4. Run the bot: `python bot.py`.

## Economy & Games
- Every user starts with **$500** cash automatically (stored in SQLite at `data/economy.db`).
- `/balance` — check your cash (embed with ??).
- `/daily` — claim a daily **$50** (24h cooldown).
- `/store` — view Riot's Market items.
- `/buy` — purchase by typing the 3-digit ID (or legacy name). Items are unique/permanent; one per user.
- `/inventory` — view your owned items.
- `/rob` — barehand robbery: 50/50 success, 5m cooldown per target; fail can cost you money.
- Weapons: `/stab` (knife 101), `/shoot` (pistol 102), `/dildofy` (dildo 103) with per-target cooldowns and varying steal ranges.
- Defenses: `/spray` (Spicy Cologne blocks knife 5m), `/bangflag` (Bang Flag Jammer blocks pistol 3m), `/onesie` (Chastity Onesie blocks dildo 4m); all have 1h cooldown after activation.
- `/rps` — Rock/Paper/Scissors vs bot or challenge a player with a wager.
- `/blackjack` — play vs bot dealer or challenge a player with a wager.

## Message Sniping
- `/snipe` — most recent deleted message in the channel (kept 10s).
- `/esnipe` — most recent edited message in the channel (kept 10s).

## Status (Admins)
- `/status` — opens a modal for admins to set activity (Playing/Listening/Watching/Streaming), status text, optional stream URL, and optional avatar URL.

## Notes
- The bot requires the **Message Content Intent** enabled in the Discord Developer Portal (Your App ? Bot ? Privileged Gateway Intents).
- Slash commands may take a minute to propagate globally after the first sync. Re-run the bot if commands seem missing.
- The bot is slash-only; text commands are ignored except when mentioning the bot.
- Avatar changes are rate limited by Discord (roughly 2 per hour); avoid frequent updates.
