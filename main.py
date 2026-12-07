import os
import asyncio
import logging
import sqlite3
from datetime import datetime, timezone

import aiohttp
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("ig-monitor")

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
CHECK_INTERVAL = max(60, int(os.getenv("CHECK_INTERVAL_SECONDS", "300")))
DB_PATH = os.getenv("DATABASE_PATH", "monitor.db")

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS monitored (
        username TEXT PRIMARY KEY, status TEXT NOT NULL,
        observed_at TEXT NOT NULL, changed_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT,
        old_status TEXT, new_status TEXT, observed_at TEXT,
        duration_seconds INTEGER
    )""")
    conn.commit()
    return conn

def admin(update: Update) -> bool:
    return bool(update.effective_user and update.effective_user.id == ADMIN_ID)

async def profile_status(session: aiohttp.ClientSession, username: str) -> str:
    # Instagram does not expose an official public API for ban/verification status.
    # HTTP results are only observational and may be blocked, rate-limited, or ambiguous.
    url = f"https://www.instagram.com/{username}/"
    try:
        async with session.get(url, headers={"User-Agent": "Mozilla/5.0"}, allow_redirects=True) as r:
            if r.status == 200:
                return "available"
            if r.status in (404,):
                return "unavailable"
            return "unknown"
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return "unknown"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not admin(update):
        return
    await update.message.reply_text(
        "IG Monitor ready. Commands:\n/add username\n/remove username\n/list\n/history username\n"
        "Status is based on periodic public-page checks, not official ban evidence."
    )

async def add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not admin(update):
        return
    if not context.args:
        await update.message.reply_text("Usage: /add username")
        return
    username = context.args[0].lstrip("@").strip().lower()
    if not username or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789._" for c in username):
        await update.message.reply_text("Please enter a valid Instagram username.")
        return
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
        status = await profile_status(session, username)
    timestamp = now_iso()
    conn = db()
    conn.execute("INSERT OR REPLACE INTO monitored VALUES (?, ?, ?, ?)",
                 (username, status, timestamp, timestamp))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"Monitoring @{username}. Initial observed status: {status}.")

async def remove(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not admin(update):
        return
    if not context.args:
        await update.message.reply_text("Usage: /remove username")
        return
    username = context.args[0].lstrip("@").lower()
    conn = db()
    cur = conn.execute("DELETE FROM monitored WHERE username=?", (username,))
    conn.commit()
    conn.close()
    await update.message.reply_text("Removed." if cur.rowcount else "Username not found.")

async def listing(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not admin(update):
        return
    conn = db()
    rows = conn.execute("SELECT username,status,observed_at FROM monitored ORDER BY username").fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("No accounts monitored yet.")
        return
    await update.message.reply_text("\n".join(f"@{u}: {s} (checked {t})" for u,s,t in rows))

async def history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not admin(update):
        return
    if not context.args:
        await update.message.reply_text("Usage: /history username")
        return
    username = context.args[0].lstrip("@").lower()
    conn = db()
    rows = conn.execute("SELECT old_status,new_status,observed_at,duration_seconds FROM events WHERE username=? ORDER BY id DESC LIMIT 15", (username,)).fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("No observed status changes for that username.")
        return
    lines = [f"{old} → {new} at {ts}; previous state lasted {secs}s" for old,new,ts,secs in rows]
    await update.message.reply_text("\n".join(lines))

async def monitor(app: Application):
    while True:
        conn = db()
        rows = conn.execute("SELECT username,status,changed_at FROM monitored").fetchall()
        conn.close()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            for username, old, changed_at in rows:
                new = await profile_status(session, username)
                if new == "unknown" or new == old:
                    continue
                timestamp = now_iso()
                try:
                    previous = datetime.fromisoformat(changed_at)
                    duration = max(0, int((datetime.now(timezone.utc)-previous).total_seconds()))
                except ValueError:
                    duration = None
                conn = db()
                conn.execute("UPDATE monitored SET status=?, observed_at=?, changed_at=? WHERE username=?",
                             (new, timestamp, timestamp, username))
                conn.execute("INSERT INTO events(username,old_status,new_status,observed_at,duration_seconds) VALUES(?,?,?,?,?)",
                             (username, old, new, timestamp, duration))
                conn.commit()
                conn.close()
                try:
                    await app.bot.send_message(ADMIN_ID, f"@{username}: {old} → {new}\nObserved at {timestamp}\nPrevious observed state duration: {duration}s")
                except Exception:
                    log.exception("Could not send status notification")
        await asyncio.sleep(CHECK_INTERVAL)

async def post_init(app: Application):
    app.create_task(monitor(app))

def main():
    db().close()
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("add", add))
    app.add_handler(CommandHandler("remove", remove))
    app.add_handler(CommandHandler("list", listing))
    app.add_handler(CommandHandler("history", history))
    app.run_polling()

if __name__ == "__main__":
    main()
