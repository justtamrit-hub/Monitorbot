# Instagram Monitor Bot (starter)

Telegram bot that periodically checks public Instagram profile pages and records **observed** availability transitions.

## Important accuracy note
Instagram does not provide an official public API to query account bans, unbans, removals, or verification timestamps. A public-page HTTP check is imperfect: login walls, rate limits, transient errors, privacy settings, and Instagram changes can produce ambiguous results. The bot therefore records `available`, `unavailable`, or `unknown`, and reports observation times—not definitive enforcement events. Timing is bounded by the polling interval.

## Deploy on Railway
1. Deploy this repository as a Python service.
2. Add environment variables:
   - `BOT_TOKEN`: Telegram bot token (keep secret)
   - `ADMIN_ID`: your numeric Telegram user ID
   - `CHECK_INTERVAL_SECONDS`: optional, default 300 (minimum 60)
   - `DATABASE_PATH`: optional, default `monitor.db`
3. Use a persistent Railway volume and set `DATABASE_PATH` to a file on that volume; otherwise SQLite history may be lost on redeploy.
4. Start command: `python main.py`

## Telegram commands
- `/start`
- `/add username`
- `/remove username`
- `/list`
- `/history username`

Only the configured admin user can use commands. Do not commit tokens or credentials.
