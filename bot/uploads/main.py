#!/usr/bin/env python3

"""
Engagement Telegram Bot - Multi-group aware refactor

Features:
- Multi-group support: sessions, drops, signout are scoped by chat_id (group).
- Global user reputation and X ID mapping remain global.
- Groups auto-registered when bot is added or when /startsession is first used.
- Preserves all original admin and user commands and behavior, refactored for group isolation.
- Uses aiosqlite, python-telegram-bot v22.5 async.

Setup:
1. Install dependencies:
   pip install python-telegram-bot==22.5 aiosqlite python-dotenv aioratelimiter

2. Edit BOT_TOKEN and ADMIN_IDS below.

"""

import os
import re
import csv
import asyncio
import aiosqlite
import logging
import random
import time
import html
from datetime import datetime, timedelta, timezone, time
from dotenv import load_dotenv
from typing import Optional, Tuple, List
from io import StringIO
from urllib.parse import urlparse
from collections import defaultdict
from telegram import (
    Update, ChatPermissions, ChatMemberUpdated, Bot,
    InlineKeyboardButton, InlineKeyboardMarkup
)
from telegram.error import Forbidden, BadRequest, TelegramError
from telegram.constants import ParseMode
from telegram.helpers import escape_markdown
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler,
    filters, ContextTypes, ChatMemberHandler, JobQueue, AIORateLimiter,
)

from config import BOT_TOKEN, ADMIN_IDS


# Logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


# Rate Limit Reminders (Prevent Spam)
last_reminder = defaultdict(float)

# ----------------------------
# CONFIGURATION (EDIT THESE)
# ----------------------------
DB_FILE = "engagement.db"

# ----------------------------
# Regex for X link detection
# ----------------------------
X_LINK_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:x\.com|twitter\.com)/([^/]+)/status/(\d+)", re.IGNORECASE)

# ----------------------------
# Helpers & DB Initialization
# ----------------------------
def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


async def init_db():
    """Create DB and tables if they don't exist - COMPLETE NEW SCHEMA"""
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("PRAGMA journal_mode=DELETE;")

        await db.executescript(
            """
            ----------------------------------------------------
            -- Groups allowed to use the bot
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS groups (
                chat_id INTEGER PRIMARY KEY,
                title TEXT,
                joined_at TEXT
            );

            ----------------------------------------------------
            -- XID mapping for users (Telegram → X username)
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS xid_map (
                tg_id INTEGER PRIMARY KEY,
                tg_username TEXT,
                x_username TEXT,
                pending_x TEXT
            );

            ----------------------------------------------------
            -- SESSION MODE TABLES (unchanged)
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY,
                chat_id INTEGER,
                chat_title TEXT,
                start_time TEXT,
                end_time TEXT,
                active INTEGER DEFAULT 0,
                signout_active INTEGER DEFAULT 0,
                signout_start TEXT,
                signout_end TEXT,
                start_message_id INTEGER
            );

            CREATE TABLE IF NOT EXISTS drops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                -- OLD SESSION FIELDS
                session_id INTEGER,
                chat_id INTEGER,
                tg_id INTEGER,
                tg_username TEXT,
                x_username TEXT,
                link TEXT,
                timestamp TEXT,
                message_id INTEGER,

                -- NEW FIELDS FOR TOPIC / N-LINKS MODE
                topic_id INTEGER,
                bot_message_id INTEGER,
                accepted INTEGER DEFAULT 0,
                accepted_at TEXT,

                UNIQUE (session_id, chat_id, tg_id)
            );

            CREATE TABLE IF NOT EXISTS done (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER,
                chat_id INTEGER,
                tg_id INTEGER,
                tg_username TEXT,
                timestamp TEXT,
                UNIQUE (session_id, chat_id, tg_id)
            );

            ----------------------------------------------------
            -- Banned users + reputation
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS banned (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id INTEGER,
                tg_username TEXT,
                x_username TEXT,
                reason TEXT,
                timestamp TEXT
            );

            CREATE TABLE IF NOT EXISTS reputation (
                tg_id INTEGER PRIMARY KEY,
                score INTEGER DEFAULT 0
            );

            ----------------------------------------------------
            -- Group settings
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS group_settings (
                chat_id INTEGER PRIMARY KEY,
                reminder_interval INTEGER DEFAULT 10,
                media_only INTEGER DEFAULT 0
            );

            ----------------------------------------------------
            -- Temporary bans
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS temp_bans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER,
                tg_id INTEGER,
                unban_time TEXT
            );

            ----------------------------------------------------
            -- Store all session messages
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS session_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER,
                chat_id INTEGER,
                message_id INTEGER
            );

            ----------------------------------------------------
            -- Pending outbound messages
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS pending_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                text TEXT,
                parse_mode TEXT,
                group_id INTEGER,
                timestamp TEXT
            );

            ----------------------------------------------------
            -- Defaulter bans
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS defaulter_bans (
                chat_id BIGINT NOT NULL,
                user_id BIGINT NOT NULL,
                until_date TIMESTAMP NOT NULL,
                restricted BOOLEAN DEFAULT FALSE,
                reason TEXT,
                PRIMARY KEY (chat_id, user_id)
            );

            ----------------------------------------------------
            -- Allowed groups
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS allowed_groups (
                chat_id INTEGER PRIMARY KEY,
                title TEXT,
                approved INTEGER DEFAULT 0,
                added_by INTEGER,
                added_at TEXT
            );

            ----------------------------------------------------
            -- NEW TOPIC SYSTEM TABLE
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS topics (
                topic_id INTEGER PRIMARY KEY,
                group_id INTEGER NOT NULL,
                topic_name TEXT,
                mode TEXT DEFAULT 'session',  -- session | links:N
                approved INTEGER DEFAULT 0,
                signout_topic_id INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_topics_group ON topics(group_id);

            ----------------------------------------------------
            -- NEW REACTIONS TABLE (FOR N-LINKS MODE)
            ----------------------------------------------------
            CREATE TABLE IF NOT EXISTS reactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                drop_id INTEGER NOT NULL,
                reacted_by_tg_id INTEGER NOT NULL,
                reacted_by_tg_username TEXT,
                emoji TEXT,
                reacted_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(drop_id, reacted_by_tg_id)
            );

            CREATE INDEX IF NOT EXISTS idx_reactions_drop ON reactions(drop_id);
            CREATE INDEX IF NOT EXISTS idx_reactions_user ON reactions(reacted_by_tg_id);

            """
        )

        await db.commit()

# ─────────────────────────────────────

async def is_allowed_group(chat_id: int) -> bool:
    """Return True if the group is approved (via .env or DB)."""
    # ✅ Step 1: Allow groups in environment
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute(
            "SELECT approved FROM allowed_groups WHERE chat_id=?", (chat_id,)
        )
        row = await cur.fetchone()
        if row and row[0] == 1:
            return True

    return False




# --- Helper to get relevant session ---
async def get_relevant_session(chat_id: int) -> Tuple[Optional[int], Optional[str]]:
    """
    Returns (session_id, session_type)
    session_type is one of: 'current session', 'signout period', or 'last concluded session'
    """
    session_id = await get_active_session_id(chat_id)
    if session_id:
        return session_id, "current session"

    session_id = await get_signout_active_session_id(chat_id)
    if session_id:
        return session_id, "signout period"

    session_id = await get_last_concluded_session_id(chat_id)
    if session_id:
        return session_id, "last concluded session"

    return None, None
    
async def get_user_display_name(context, user_id: int) -> str:
    """
    Returns a display name suitable for messages:
    - If the user has a Telegram username → return username (DO NOT prepend '@' here)
    - Else if first/last name exists → return "Firstname Lastname"
    - Else → fallback to "user.id"
    """
    try:
        user = await context.bot.get_chat(user_id)
        if user.username:
            return user.username  # DO NOT add '@' here; functions will prepend only if needed
        elif user.first_name or user.last_name:
            return f"{user.first_name or ''} {user.last_name or ''}".strip()
        else:
            return f"user.{user.id}"
    except:
        return f"user.{user_id}"
        


# ----------------------------
# Group registration
# ----------------------------


async def get_x_username(tg_id: int) -> Optional[str]:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT x_username FROM xid_map WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        return row[0] if row else None

async def migrate_db():
    """Minimal migration for future upgrades."""
    try:
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:

            # Ensure message_id exists (backward compatibility)
            try:
                await db.execute("ALTER TABLE drops ADD COLUMN message_id INTEGER")
            except Exception:
                pass

            # Remove duplicates (old logic)
            await db.execute("DELETE FROM drops WHERE id NOT IN (SELECT min(id) FROM drops GROUP BY session_id, chat_id, tg_id)")
            await db.execute("DELETE FROM done WHERE id NOT IN (SELECT min(id) FROM done GROUP BY session_id, chat_id, tg_id)")

            await db.commit()

    except Exception as e:
        logger.error(f"Migration failed: {e}")




async def ensure_group_registered(chat_id: int, title: str = None):
    """Register a group in the groups table if not exists"""
    try:
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur = await db.execute("SELECT 1 FROM groups WHERE chat_id=?", (chat_id,))
            if not await cur.fetchone():
                await db.execute("INSERT INTO groups (chat_id, title, joined_at) VALUES (?,?,?)", (chat_id, title or "", now))
                await db.commit()
                logger.info(f"Registered new group {chat_id} ({title})")
    except Exception as e:
        logger.error(f"Failed to register group {chat_id}: {e}")


# ----------------------------
# Topic helpers
# ----------------------------
async def get_topic(chat_id: int, topic_id: int):
    """Return topic row dict or None for a thread/topic in a group."""
    if not topic_id:
        return None
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute(
            "SELECT topic_id, group_id, topic_name, mode, approved, signout_topic_id, created_at FROM topics WHERE topic_id=? AND group_id=?",
            (topic_id, chat_id)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return {
            "topic_id": row[0],
            "group_id": row[1],
            "topic_name": row[2],
            "mode": row[3],
            "approved": bool(row[4]),
            "signout_topic_id": row[5],
            "created_at": row[6],
        }

async def register_topic_if_missing(chat_id: int, topic_id: int, topic_name: str = ""):
    """Create a topics row if absent (approved defaults to 0). Useful if you want auto-discovery."""
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("""
            INSERT OR IGNORE INTO topics (topic_id, group_id, topic_name, approved)
            VALUES (?, ?, ?, 0)
        """, (topic_id, chat_id, topic_name or ""))
        await db.commit()


async def get_last_accepted_for_user_in_topic(tg_id: int, topic_id: int):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute(
            "SELECT accepted_at FROM drops WHERE tg_id=? AND topic_id=? AND accepted=1 ORDER BY accepted_at DESC LIMIT 1",
            (tg_id, topic_id)
        )
        row = await cur.fetchone()
        return row[0] if row and row[0] else None


async def count_user_reacted_distinct_drops_since(tg_id: int, topic_id: int, since_ts: Optional[str]):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        if since_ts:
            cur = await db.execute("""
                SELECT COUNT(DISTINCT r.drop_id)
                FROM reactions r
                JOIN drops d ON d.id = r.drop_id
                WHERE r.reacted_by_tg_id = ?
                  AND d.topic_id = ?
                  AND d.timestamp > ?
            """, (tg_id, topic_id, since_ts))
        else:
            cur = await db.execute("""
                SELECT COUNT(DISTINCT r.drop_id)
                FROM reactions r
                JOIN drops d ON d.id = r.drop_id
                WHERE r.reacted_by_tg_id = ?
                  AND d.topic_id = ?
            """, (tg_id, topic_id))
        row = await cur.fetchone()
        return row[0] if row else 0


# ----------------------------
# Callback query handler for N-links reaction button
# data format: nreact:<drop_id>
# ----------------------------

async def handle_nreaction_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Callback when someone presses ✔ I engaged on a drop inside links:N topics."""
    query = update.callback_query
    user = query.from_user
    user_id = user.id

    await query.answer()

    try:
        drop_id = int(query.data.split(":")[1])
    except:
        return await query.answer("Invalid reaction.", show_alert=True)

    # 1️⃣ Get drop details
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("""
            SELECT tg_id, tg_username, topic_id, chat_id, accepted
            FROM drops WHERE id=?
        """, (drop_id,))
        row = await cur.fetchone()

    if not row:
        return await query.answer("This drop no longer exists.", show_alert=True)

    owner_id, owner_username, topic_id, chat_id, already_accepted = row

    if already_accepted:
        return await query.answer("This drop is already accepted.", show_alert=True)

    # 2️⃣ Prevent user reacting to their own drop
    if user_id == owner_id:
        return await query.answer("You cannot react to your own drop.", show_alert=True)

    # 3️⃣ Prevent double reaction
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("""
            SELECT COUNT(*) FROM reactions
            WHERE drop_id=? AND reacted_by_tg_id=?
        """, (drop_id, user_id))
        count = (await cur.fetchone())[0]

    if count > 0:
        return await query.answer("You already engaged this drop.", show_alert=True)

    # 4️⃣ Insert reaction
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("""
            INSERT INTO reactions (drop_id, reacted_by_tg_id, reacted_by_tg_username, emoji)
            VALUES (?, ?, ?, '✔')
        """, (drop_id, user_id, user.username or ""))
        await db.commit()

    # 5️⃣ Count how many UNIQUE drops the OWNER has engaged since last accepted
    last_accepted = await get_last_accepted_for_user_in_topic(owner_id, topic_id)
    reacted_count = await count_user_reacted_distinct_drops_since(owner_id, topic_id, last_accepted)

    # 6️⃣ Get required count for this topic (parse "links:N")
    topic_row = await get_topic(chat_id, topic_id)
    mode = topic_row["mode"]
    m = re.search(r"(\d+)", mode)
    required_n = int(m.group(1)) if m else 20

    remaining = required_n - reacted_count

    # 7️⃣ If completed → accept ALL pending drops by owner in this topic
    if remaining <= 0:
        now_iso = datetime.now(timezone.utc).isoformat()

        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            # Mark all user's drops in this topic as accepted
            await db.execute("""
                UPDATE drops
                SET accepted=1, accepted_at=?
                WHERE topic_id=? AND tg_id=? AND accepted=0
            """, (now_iso, topic_id, owner_id))
            await db.commit()

        # Edit bot message to show ACCEPTED
        try:
            await query.edit_message_text("🎉 Drop accepted! Engagement requirement met.")
        except:
            pass

        # Notify the owner
        await safe_send_dm(
            context,
            owner_id,
            f"🎉 Your drop in topic {topic_id} has been ACCEPTED!\nYou met the required {required_n} engagements.",
            group_id=chat_id
        )

        return




async def handle_links_drop(update: Update, context: ContextTypes.DEFAULT_TYPE, topic_row_or_id, required_n: int):
    """
    Handles drops inside a 'links:N' topic.
    topic_row_or_id may be either a topic dict (from get_topic) or the topic_id (int).
    """
    message = update.message
    if not message or not message.text:
        return

    chat = update.effective_chat
    chat_id = chat.id
    thread_id = getattr(message, "message_thread_id", None)
    user = update.effective_user
    text = message.text.strip()

    # Normalize topic_id
    if isinstance(topic_row_or_id, dict):
        topic_id = topic_row_or_id["topic_id"]
    else:
        topic_id = int(topic_row_or_id)

    # Extract X link
    res = extract_x_from_link(text)
    if not res:
        # Not a valid X link inside links topic -> delete & notify
        try:
            await message.delete()
        except Exception:
            pass
        await safe_send_dm(context, user.id, f"❌ Please drop a valid X link in this topic (requires {required_n} engagements).", group_id=chat_id)
        return

    x_username, status_id = res

    # Ensure user mapping exists (optional)
    try:
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            await db.execute(
                "INSERT OR IGNORE INTO xid_map (tg_id, tg_username, x_username) VALUES (?, ?, ?)",
                (user.id, user.username or "", x_username)
            )
            await db.commit()
    except Exception as e:
        logger.error(f"Failed to upsert xid_map for {user.id}: {e}")

    # Determine last accepted time for this user in this topic
    last_accepted = await get_last_accepted_for_user_in_topic(user.id, topic_id)

    # Count how many distinct drops this user has reacted to in this topic since last accepted
    reacted_count = await count_user_reacted_distinct_drops_since(user.id, topic_id, last_accepted)

    # If user has enough reactions already, ACCEPT immediately
    now_iso = datetime.now(timezone.utc).isoformat()
    if reacted_count >= required_n:
        # Accept drop: insert record with accepted=1, accepted_at=now
        try:
            async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                await db.execute("""
                    INSERT INTO drops (session_id, chat_id, tg_id, tg_username, x_username, link, timestamp, message_id, topic_id, bot_message_id, accepted, accepted_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """, (None, chat_id, user.id, user.username or "", x_username, text, now_iso, getattr(message, "message_id", None), topic_id, None, now_iso))
                await db.commit()
                cur = await db.execute("SELECT id FROM drops WHERE chat_id=? AND tg_id=? AND topic_id=? ORDER BY id DESC LIMIT 1", (chat_id, user.id, topic_id))
                row = await cur.fetchone()
                drop_id = row[0] if row else None
        except Exception as e:
            logger.error(f"Failed to insert accepted drop: {e}")
            drop_id = None

        # Delete original message
        try:
            await message.delete()
        except Exception:
            pass

        # Bot repost accepted message
        repost_text = f"✅ Drop accepted\nTG: @{user.username or user.id}\nX: {x_username}\n{ text }"
        try:
            bot_msg = await context.bot.send_message(chat_id=chat_id, text=repost_text, reply_to_message_id=None)
            # Update bot_message_id on the drop record
            if drop_id:
                async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                    await db.execute("UPDATE drops SET bot_message_id=?, accepted=1, accepted_at=? WHERE id=?", (bot_msg.message_id, now_iso, drop_id))
                    await db.commit()
        except Exception:
            pass

        await safe_send_dm(context, user.id, f"✅ Your drop has been accepted in topic. Thank you!", group_id=chat_id)
        return

    # If not enough reactions: record a pending drop (accepted=0), post bot repost with inline button so others can react
    try:
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            timestamp = datetime.now(timezone.utc).isoformat()
            await db.execute("""
                INSERT INTO drops (session_id, chat_id, tg_id, tg_username, x_username, link, timestamp, message_id, topic_id, accepted)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """, (None, chat_id, user.id, user.username or "", x_username, text, timestamp, getattr(message, "message_id", None), topic_id))
            await db.commit()
            cur = await db.execute("SELECT id FROM drops WHERE chat_id=? AND tg_id=? AND topic_id=? ORDER BY id DESC LIMIT 1", (chat_id, user.id, topic_id))
            row = await cur.fetchone()
            drop_id = row[0] if row else None
    except Exception as e:
        logger.error(f"Failed to record pending drop: {e}")
        drop_id = None

    # Delete original message (so only bot repost remains)
    try:
        await message.delete()
    except Exception:
        pass

    # Post bot repost with inline "I engaged" button
    bot_text = f"🔁 Pending drop — @{user.username or user.id}\nX: {x_username}\n{ text }\n\nNeeded: {required_n} engagements to accept."
    keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("✔ I engaged", callback_data=f"nreact:{drop_id}")]])
    try:
        bot_msg = await context.bot.send_message(chat_id=chat_id, text=bot_text, reply_markup=keyboard)
        # Update the drops row with bot_message_id
        if drop_id:
            async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                await db.execute("UPDATE drops SET bot_message_id=? WHERE id=?", (bot_msg.message_id, drop_id))
                await db.commit()
    except Exception as e:
        logger.error(f"Failed to post pending bot repost: {e}")

    await safe_send_dm(context, user.id, f"Your drop is pending. You currently have {reacted_count}/{required_n} engagements. Keep engaging — others can press the 'I engaged' button to count.", group_id=chat_id)
    return

async def cmd_settopicmode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    chat = update.effective_chat
    if chat.type not in ['group', 'supergroup']:
        return await update.message.reply_text("⚠️ Use this command inside the group topic you want to configure (reply in the topic).")
    # Support two modes: /settopicmode session  OR /settopicmode links:20 OR /settopicmode links 20
    args = context.args or []
    if not args:
        return await update.message.reply_text("Usage: /settopicmode <session|links:N> (run inside the topic thread)")
    mode_raw = " ".join(args)
    thread_id = getattr(update.message, "message_thread_id", None)
    if not thread_id:
        return await update.message.reply_text("⚠️ You need to run this command in the topic thread you want to configure.")
    mode = mode_raw.strip().lower()
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("""
            INSERT OR REPLACE INTO topics (topic_id, group_id, topic_name, mode, approved)
            VALUES (?, ?, ?, ?, 1)
        """, (thread_id, chat.id, f"Topic {thread_id}", mode))
        await db.commit()
    return await update.message.reply_text(f"✅ Topic {thread_id} in group set to mode '{mode}'.")


async def get_all_topics_for_group(group_id: int):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("""
            SELECT topic_id, topic_name, mode, approved, created_at
            FROM topics
            WHERE group_id=?
            ORDER BY created_at ASC
        """, (group_id,))
        rows = await cur.fetchall()

    results = []
    for t in rows:
        results.append({
            "topic_id": t[0],
            "topic_name": t[1] or "",
            "mode": t[2] or "session",
            "approved": bool(t[3]),
            "created_at": t[4],
        })
    return results


async def update_topic_mode(group_id: int, topic_id: int, mode: str):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("""
            UPDATE topics SET mode=? WHERE group_id=? AND topic_id=?
        """, (mode, group_id, topic_id))
        await db.commit()


async def update_topic_name(group_id: int, topic_id: int, name: str):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("""
            UPDATE topics SET topic_name=? WHERE group_id=? AND topic_id=?
        """, (name, group_id, topic_id))
        await db.commit()

# ============================================================
# ADMIN COMMANDS FOR TOPIC MANAGEMENT
# /approvetopic
# /unapprovetopic
# /topicmode
# /setsignouttopic
# ============================================================

# ============================================================
# TOPIC ADMIN COMMANDS  (SLASH COMMAND ENTRY POINTS)
# ============================================================

async def cmd_approve_topic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin approval of a topic using /approvetopic <topic_id>"""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return await update.message.reply_text("❌ Admin only.")

    if not context.args:
        return await update.message.reply_text("Usage:\n/approvetopic <topic_id>")

    topic_id = int(context.args[0])

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("UPDATE topics SET approved=1 WHERE topic_id=?", (topic_id,))
        await db.commit()

    await update.message.reply_text(f"🟢 Topic {topic_id} approved successfully.")


async def cmd_unapprove_topic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin unapprove topic using /unapprovetopic <topic_id>"""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return await update.message.reply_text("❌ Admin only.")

    if not context.args:
        return await update.message.reply_text("Usage:\n/unapprovetopic <topic_id>")

    topic_id = int(context.args[0])

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("UPDATE topics SET approved=0 WHERE topic_id=?", (topic_id,))
        await db.commit()

    await update.message.reply_text(f"🔴 Topic {topic_id} unapproved.")


async def cmd_topic_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin sets topic mode via command."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return await update.message.reply_text("❌ Admin only.")

    if len(context.args) < 2:
        return await update.message.reply_text(
            "Usage:\n/topicmode <topic_id> <session | links:N>"
        )

    topic_id = int(context.args[0])
    mode = context.args[1]

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("UPDATE topics SET mode=? WHERE topic_id=?", (mode, topic_id))
        await db.commit()

    await update.message.reply_text(f"⚙️ Topic {topic_id} mode updated → {mode}")


async def cmd_set_signout_topic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin sets a topic as the signout topic (via slash command)."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return await update.message.reply_text("❌ Admin only.")

    if len(context.args) < 2:
        return await update.message.reply_text("Usage:\n/setsignouttopic <topic_id> <signout_topic_id>")

    topic_id = int(context.args[0])
    signout_topic_id = int(context.args[1])

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute(
            "UPDATE topics SET signout_topic_id=? WHERE topic_id=?",
            (signout_topic_id, topic_id)
        )
        await db.commit()

    await update.message.reply_text(f"📝 Topic {topic_id} now uses signout topic {signout_topic_id}.")



async def get_effective_mode(chat_id: int, thread_id: int | None):
    """
    Returns tuple: (mode, source)
    source = 'topic' or 'group'
    """
    # 1. Topic mode override
    if thread_id:
        topic = await get_topic(chat_id, thread_id)
        if topic and topic["approved"]:
            return topic["mode"], "topic"

    # 2. Group default mode
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT default_mode FROM group_settings WHERE chat_id=?", (chat_id,))
        row = await cur.fetchone()

    return (row[0] if row else "session", "group")





# ----------------------------
# Session / signout helpers (group-scoped)
# ----------------------------

async def ensure_user_in_xid_map(tg_id: int, tg_username: str, x_username: str = None):
    """
    Ensure a user exists in xid_map.
    If not, create a row. Optionally, set their X username.
    """
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT x_username FROM xid_map WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        if not row:
            # User doesn't exist yet
            await db.execute(
                "INSERT INTO xid_map (tg_id, tg_username, x_username) VALUES (?, ?, ?)",
                (tg_id, tg_username, x_username or "")
            )
            await db.commit()
        elif x_username and (not row[0] or row[0] == ""):
            # Update X username if missing
            await db.execute(
                "UPDATE xid_map SET x_username=? WHERE tg_id=?",
                (x_username, tg_id)
            )
            await db.commit()

async def get_active_session_id(chat_id: int) -> Optional[int]:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT id FROM sessions WHERE active=1 AND chat_id=? ORDER BY id DESC LIMIT 1", (chat_id,))
        row = await cur.fetchone()
        return row[0] if row else None

async def start_new_session(chat_id: int, chat_title: str = None) -> int:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        while True:
            session_id = random.randint(10000000, 99999999)
            cur = await db.execute("SELECT id FROM sessions WHERE id=?", (session_id,))
            if not await cur.fetchone():
                break
        now = datetime.now(timezone.utc).isoformat()
        await db.execute(
            "INSERT INTO sessions (id, chat_id, chat_title, start_time, active) VALUES (?,?,?,?,1)",
            (session_id, chat_id, chat_title or "", now)
        )
        await db.commit()
        return session_id

async def end_session_by_id(session_id: int, chat_id: int):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        now = datetime.now(timezone.utc).isoformat()
        await db.execute("UPDATE sessions SET end_time=?, active=0 WHERE id=? AND chat_id=?", (now, session_id, chat_id))
        await db.commit()
        # Verify
        cur = await db.execute("SELECT active FROM sessions WHERE id=? AND chat_id=?", (session_id, chat_id))
        row = await cur.fetchone()
        if row[0] != 0:
            logger.error(f"Failed to end session {session_id} in {chat_id}")

async def get_signout_active_session_id(chat_id: int) -> Optional[int]:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT id FROM sessions WHERE signout_active=1 AND chat_id=? ORDER BY id DESC LIMIT 1", (chat_id,))
        row = await cur.fetchone()
        return row[0] if row else None

async def start_signout(session_id: int, chat_id: int):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        now = datetime.now(timezone.utc).isoformat()
        await db.execute("UPDATE sessions SET signout_start=?, signout_active=1 WHERE id=? AND chat_id=?", (now, session_id, chat_id))
        await db.commit()

async def end_signout(session_id: int, chat_id: int):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        now = datetime.now(timezone.utc).isoformat()
        await db.execute("UPDATE sessions SET signout_end=?, signout_active=0 WHERE id=? AND chat_id=?", (now, session_id, chat_id))
        await db.commit()
        # Verify
        cur = await db.execute("SELECT signout_active FROM sessions WHERE id=? AND chat_id=?", (session_id, chat_id))
        row = await cur.fetchone()
        if row[0] != 0:
            logger.error(f"Failed to end signout for session {session_id} in {chat_id}")

async def get_last_concluded_session_id(chat_id: int) -> Optional[int]:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("""
            SELECT id
            FROM sessions
            WHERE chat_id = ?
              AND active = 0
              AND signout_active = 0
              AND end_time IS NOT NULL
            ORDER BY end_time DESC
            LIMIT 1
        """, (chat_id,))
        row = await cur.fetchone()
        return row[0] if row else None

async def delete_message_later(bot, chat_id, message_id, delay_sec: int):
    await asyncio.sleep(delay_sec)
    try:
        await bot.delete_message(chat_id, message_id)
        print(f"[delete_message_later] ✅ Deleted message {message_id} in {chat_id}")
    except TelegramError as e:
        print(f"[delete_message_later] ⚠️ Failed to delete message {message_id}: {e}")

async def safe_send_dm(
    context_or_bot,
    user_id: int,
    text: str,
    group_id: int = None,
    parse_mode: str = "MarkdownV2",
    disable_preview: bool = True,
    disable_notification: bool = False,
):
    """
    Safely sends a DM to a user.
    - Primary: send with requested parse_mode (MarkdownV2 by default)
    - If Forbidden (user hasn't started bot), post a group notice with an inline button
      linking to the bot (clickable) and auto-delete that notice after 60s.
    - If MarkdownV2 BadRequest, retry with HTML.
    - Works with either a Context (context.bot) or a Bot instance.
    Returns True if DM sent, False otherwise.
    """
    bot = context_or_bot.bot if hasattr(context_or_bot, "bot") else context_or_bot

    def escape_if_needed(txt):
        if parse_mode and parse_mode.lower() in ["markdownv2", "markdown_v2"]:
            return escape_markdown(txt, version=2)
        return txt

    safe_text = escape_if_needed(text)

    try:
        await bot.send_message(
            chat_id=user_id,
            text=safe_text,
            parse_mode=parse_mode,
            disable_web_page_preview=disable_preview,
            disable_notification=disable_notification,
        )
        # Successful DM
        print(f"[safe_send_dm] ✅ Sent DM to {user_id}")
        return True

    except Forbidden as e:
        # User hasn't started the bot / blocked bot
        print(f"[safe_send_dm] ⚠️ Forbidden sending DM to {user_id}: {e}")
        if not group_id:
            return False

        try:
            me = await bot.get_me()
            # Try to get user's chat (to pick a display name)
            try:
                user_obj = await bot.get_chat(user_id)
                username = user_obj.username or user_obj.first_name or f"user.{user_id}"
            except Exception:
                username = f"user.{user_id}"

            # Build a clean HTML notice + inline button that links to the bot
            bot_username = me.username or "the_bot"
            bot_url = f"https://t.me/{bot_username}"

            # Use HTML (safer here); escape display parts
            display_user = html.escape(f"@{username}") if username and not username.startswith("user.") else html.escape(username)
            notice_text = (
                f"{display_user}\n\n"
                f"I tried to send you a message but you haven't started this bot yet.\n\n"
                f"Please open the bot using the button below — I'll send the message instantly after you start it."
            )

            keyboard = InlineKeyboardMarkup(
                [[InlineKeyboardButton(f"Open @{bot_username}", url=bot_url)]]
            )

            sent_msg = await bot.send_message(
                chat_id=group_id,
                text=notice_text,
                parse_mode="HTML",
                reply_markup=keyboard,
                disable_notification=True,
            )

            # Auto-delete the group notice after 60 seconds (uses your delete_message_later)
            asyncio.create_task(delete_message_later(bot, group_id, sent_msg.message_id, 60))
            print(f"[safe_send_dm] 📨 Notified group {group_id} about user {user_id} (auto-delete queued)")
        except TelegramError as e2:
            print(f"[safe_send_dm] ⚠️ Failed to notify group {group_id}: {e2}")
        return False

    except BadRequest as e:
        # Probably formatting issue with MarkdownV2 — try HTML fallback
        print(f"[safe_send_dm] ⚠️ BadRequest when sending DM to {user_id}: {e}; retrying with HTML.")
        try:
            await bot.send_message(
                chat_id=user_id,
                text=text,  # send original unescaped text with HTML parse
                parse_mode="HTML",
                disable_web_page_preview=disable_preview,
                disable_notification=disable_notification,
            )
            print(f"[safe_send_dm] ✅ Sent DM to {user_id} using HTML fallback")
            return True
        except Exception as e2:
            print(f"[safe_send_dm] ❌ Retry (HTML) failed for {user_id}: {e2}")
            return False

    except TelegramError as e:
        print(f"[safe_send_dm] ❌ TelegramError sending DM to {user_id}: {e}")
        return False

    except Exception as e:
        print(f"[safe_send_dm] ❌ Unexpected error sending DM to {user_id}: {e}")
        return False

async def cmd_setdefaultmode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user

    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    if not context.args:
        return await update.message.reply_text(
            "Usage:\n"
            "/setdefaultmode session\n"
            "/setdefaultmode links:20\n"
            "/setdefaultmode disabled"
        )

    mode = context.args[0].lower()

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("""
            INSERT INTO group_settings (chat_id, default_mode)
            VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET default_mode=excluded.default_mode
        """, (chat.id, mode))
        await db.commit()

    return await update.message.reply_text(f"✅ Group default mode set to: {mode}")


# ----------------------------
# Drops / Done / Reputation / Bans (group-aware where appropriate)
# ----------------------------
def extract_x_from_link(link: str) -> Optional[Tuple[str, str]]:
    link_clean = link.split('?')[0].rstrip('/')
    m = X_LINK_RE.search(link_clean)
    if not m:
        return None
    return m.group(1), m.group(2)

async def add_drop(session_id: int, chat_id: int, tg_id: int, tg_username: str, x_username: str, link: str, message_id: Optional[int] = None):
    try:
        # Ensure x_username includes @
        if not x_username.startswith('@'):
            x_username = f"@{x_username}"
        logger.info(f"Attempting to record drop: session_id={session_id}, chat_id={chat_id}, tg_id={tg_id}, x_username={x_username}, link={link[:50]}...")
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            # Check if drops table exists
            cur = await db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='drops'")
            if not await cur.fetchone():
                logger.error("❌ Drops table does not exist in database!")
                raise Exception("Drops table missing")
            logger.info("✅ Drops table exists.")
            # Insert the drop
            timestamp = datetime.now(timezone.utc).isoformat()
            await db.execute(
                "INSERT INTO drops (session_id, chat_id, tg_id, tg_username, x_username, link, timestamp, message_id) VALUES (?,?,?,?,?,?,?,?)",
                (session_id, chat_id, tg_id, tg_username, x_username, link, timestamp, message_id)
            )
            logger.info("✅ Insert executed successfully.")
            await db.commit()
            logger.info("✅ Commit successful.")
            # Post-insert verification
            cur = await db.execute(
                "SELECT id, timestamp FROM drops WHERE session_id=? AND chat_id=? AND tg_id=? AND link=? ORDER BY id DESC LIMIT 1",
                (session_id, chat_id, tg_id, link)
            )
            row = await cur.fetchone()
            if not row:
                logger.error("❌ Post-insert verification failed: drop not found in database after insert.")
                raise Exception("Drop insert verification failed")
            logger.info(f"✅ Post-insert verification successful: drop ID {row[0]} recorded at {row[1]}")
    except Exception as e:
        logger.error(f"❌ Failed to add drop for tg_id={tg_id} in session {session_id}: {e}")
        raise

async def add_done(session_id: int, chat_id: int, tg_id: int, tg_username: str):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute(
            "INSERT INTO done (session_id, chat_id, tg_id, tg_username, timestamp) VALUES (?,?,?,?,?)",
            (session_id, chat_id, tg_id, tg_username, datetime.now(timezone.utc).isoformat())
        )
        await db.commit()


async def record_session_message(session_id: int, chat_id: int, message_id: int):
    if not session_id or not message_id:
        return
    try:
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            await db.execute("INSERT INTO session_messages (session_id, chat_id, message_id) VALUES (?,?,?)", (session_id, chat_id, message_id))
            await db.commit()
    except Exception as e:
        logger.error(f"Failed to record session message {message_id} for session {session_id} in chat {chat_id}: {e}")

async def send_group_message_and_record(context, chat_id: int, text: str, **kwargs):
    """Send a message to the group and record its ID if session or signout is active."""
    message = await context.bot.send_message(chat_id=chat_id, text=text, **kwargs)
    # Check if session or signout active
    session_id = await get_active_session_id(chat_id) or await get_signout_active_session_id(chat_id)
    if session_id:
        await record_session_message(session_id, chat_id, message.message_id)
    return message

async def ban_user(tg_id: int, tg_username: str, x_username: str, reason: str):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute(
            "INSERT INTO banned (tg_id, tg_username, x_username, reason, timestamp) VALUES (?,?,?,?,?)",
            (tg_id, tg_username, x_username, reason, datetime.now(timezone.utc).isoformat())
        )
        await db.commit()

async def get_drops_by_session(session_id: int, chat_id: int):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT tg_id, tg_username, x_username, link, timestamp FROM drops WHERE session_id=? AND chat_id=?", (session_id, chat_id))
        return await cur.fetchall()

async def get_all_droppers(session_id: int, chat_id: int):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT DISTINCT tg_id, tg_username, x_username FROM drops WHERE session_id=? AND chat_id=?", (session_id, chat_id))
        return await cur.fetchall()

async def user_has_drop_in_session(session_id: int, chat_id: int, tg_id: int) -> bool:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT COUNT(*) FROM drops WHERE session_id=? AND chat_id=? AND tg_id=?", (session_id, chat_id, tg_id))
        row = await cur.fetchone()
        return row[0] > 0

async def get_drop_count(session_id: int, chat_id: int, tg_id: int) -> int:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT COUNT(*) FROM drops WHERE session_id=? AND chat_id=? AND tg_id=?", (session_id, chat_id, tg_id))
        row = await cur.fetchone()
        return row[0] if row else 0

async def get_done_users(session_id: int, chat_id: int):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT DISTINCT tg_id, tg_username FROM done WHERE session_id=? AND chat_id=?", (session_id, chat_id))
        return await cur.fetchall()

async def increment_reputation(
    tg_id: int,
    delta: int,
    context=None,
    chat_id: int = None,
    reason: str = "signout"
):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT score FROM reputation WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        old_score = row[0] if row else 0

        new_score = old_score + delta if row else delta

        if row:
            await db.execute("UPDATE reputation SET score=? WHERE tg_id=?", (new_score, tg_id))
        else:
            await db.execute("INSERT INTO reputation (tg_id, score) VALUES (?, ?)", (tg_id, new_score))

        await db.commit()

    # 🏷️ Get chat title or default to "Engagement GC"
    chat_title = "Engagement GC"
    if context and chat_id:
        try:
            chat = await context.bot.get_chat(chat_id)
            if chat and chat.title:
                chat_title = chat.title
        except Exception:
            pass

    # 📨 Send DM if context available
    if context is not None:
        try:
            if delta > 0:
                if reason == "admin":
                    await safe_send_dm(
                        context, tg_id,
                        f"✅ An admin added {delta} reputation points to you in *{chat_title}*.\n📊 Current score: {new_score}",
                        group_id=chat_id
                    )
                else:
                    await safe_send_dm(
                        context, tg_id,
                        f"✅ You gained {delta} reputation points for signing out in *{chat_title}*.\n📊 Current score: {new_score}",
                        group_id=chat_id
                    )
            else:
                await safe_send_dm(
                    context, tg_id,
                    f"❌ You lost {abs(delta)} reputation points in *{chat_title}*.\n📊 Current score: {new_score}",
                    group_id=chat_id
                )
        except Exception as e:
            logger.error(f"Failed to send rep DM to {tg_id}: {e}")

    # ⚠️ Warning threshold
    if new_score <= -30 and old_score > -30 and context is not None:
        try:
            await safe_send_dm(
                context, tg_id,
                f"⚠️ Warning: Your reputation in *{chat_title}* is now {new_score}. Please follow the rules to avoid restriction.",
                group_id=chat_id
            )
        except Exception as e:
            logger.error(f"Failed to send warning DM to {tg_id}: {e}")

    # 🚫 Global restriction for reputation <= -50
    if new_score <= -50 and old_score > -50:
        try:
            async with aiosqlite.connect(DB_FILE, timeout=30) as db_all:
                cur_all = await db_all.execute("SELECT chat_id FROM groups")
                rows_all = await cur_all.fetchall()

            perms = ChatPermissions(
                can_send_messages=False,
                can_send_media_messages=False,
                can_send_polls=False,
                can_send_other_messages=False,
                can_add_web_page_previews=False,
                can_change_info=False,
                can_invite_users=False,
                can_pin_messages=False,
            )

            for r in rows_all:
                gid = r[0]
                try:
                    if context:
                        await context.bot.restrict_chat_member(chat_id=gid, user_id=tg_id, permissions=perms)
                except Exception:
                    pass

            # 🚷 Notify user globally
            if context is not None:
                try:
                    await safe_send_dm(
                        context, tg_id,
                        f"🚫 You have been restricted across *Push HQ* groups due to low reputation ({new_score}).\nPlease contact an admin to appeal.",
                        group_id=chat_id
                    )
                except Exception:
                    pass

        except Exception as e:
            logger.error(f"Failed to apply global restrictions for {tg_id}: {e}")

async def get_reputation(tg_id: int) -> int:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT score FROM reputation WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        return row[0] if row else 0

async def get_leaderboard(limit: int = 10):
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT tg_id, score FROM reputation ORDER BY score DESC LIMIT ?", (limit,))
        return await cur.fetchall()

async def is_banned(tg_id: int) -> bool:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT COUNT(*) FROM banned WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        return row[0] > 0

async def get_group_title(chat_id: int) -> str:
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT title FROM groups WHERE chat_id=?", (chat_id,))
        row = await cur.fetchone()
        return row[0] if row and row[0] else str(chat_id)

async def record_if_session_active(chat_id: int, message_id: int):
    session_id = await get_active_session_id(chat_id) or await get_signout_active_session_id(chat_id)
    if session_id:
        await record_session_message(session_id, chat_id, message_id)

# ----------------------------
# Session summary generation
# ----------------------------
async def session_summary(session_id: int, chat_id: int) -> Tuple[int,int,int]:
    drops = await get_all_droppers(session_id, chat_id)
    total_drops = len(drops)
    done = await get_done_users(session_id, chat_id)
    done_set = {row[0] for row in done}
    droppers_set = {row[0] for row in drops}
    defaulters = droppers_set - done_set
    return total_drops, len(done_set), len(defaulters)

# ----------------------------
# Reminder & weekly tasks
# ----------------------------
REMINDER_INTERVAL_MINUTES = 10
REMINDER_TASKS = {}  # keyed by chat_id -> asyncio.Task
REMINDER_LOCK = asyncio.Lock()  # To prevent race conditions

async def send_reminders(context, chat_id, session_id):
    """Periodic reminders to defaulters for a specific group session."""
    try:
        while await get_signout_active_session_id(chat_id) == session_id:
            await asyncio.sleep(REMINDER_INTERVAL_MINUTES * 60)
            if await get_signout_active_session_id(chat_id) != session_id:
                break
            droppers = await get_all_droppers(session_id, chat_id)
            done = await get_done_users(session_id, chat_id)
            done_ids = {row[0] for row in done}
            droppers_ids = {row[0] for row in droppers}
            defaulters = droppers_ids - done_ids
            for tg_id in defaulters:
                try:
                    await safe_send_dm(context, tg_id, "⏰ Reminder: Signout period is active! Say 'done' to sign out and earn +10 rep.", group_id=chat_id)
                    await asyncio.sleep(0.5)  # Anti-flood
                except Exception as e:
                    logger.error(f"Failed reminder DM to {tg_id}: {e}")
    except asyncio.CancelledError:
        logger.info(f"Reminder task for chat {chat_id} cancelled.")
    except Exception as e:
        logger.error(f"Error in reminder loop for chat {chat_id}: {e}")

async def weekly_reputation_reset():
    """Reset all reputation scores to 0 every Monday morning African time (UTC+2)."""
    while True:
        now = datetime.now(timezone.utc)
        african_tz = timezone(timedelta(hours=2))
        now_african = now.astimezone(african_tz)
        days_until_monday = (7 - now_african.weekday()) % 7
        if days_until_monday == 0 and now_african.time() >= time(0, 0):
            days_until_monday = 7
        next_monday = now_african + timedelta(days=days_until_monday)
        next_reset = datetime.combine(next_monday.date(), time(0, 0), tzinfo=african_tz)
        next_reset_utc = next_reset.astimezone(timezone.utc)
        sleep_seconds = (next_reset_utc - now).total_seconds()
        # If it's already Monday morning, run immediately instead of sleeping
        if sleep_seconds > 0:
            await asyncio.sleep(sleep_seconds)
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            await db.execute("UPDATE reputation SET score = 0")
            await db.commit()
        logger.info("Weekly reputation reset completed (Monday morning African time).")

# ----------------------------
# Command Handlers (refactored)
# ----------------------------

async def cmd_topics(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user

    if not is_admin(user.id):
        return await update.message.reply_text("❌ Only admins can manage topics.")

    # Fetch topics for this group
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("""
            SELECT topic_id, topic_name, mode, approved, signout_topic_id
            FROM topics
            WHERE group_id=?
        """, (chat.id,))
        rows = await cur.fetchall()

    if not rows:
        return await update.message.reply_text("No topics are registered in this group.")

    text = f"🧵 <b>Topics in {chat.title}</b>\n\n"

    keyboard = []

    for topic_id, name, mode, approved, signout_topic_id in rows:
        status = "🟢 Approved" if approved else "🔴 Pending"
        text += (
            f"• <b>{name or '(no name)'}</b> — ID: <code>{topic_id}</code>\n"
            f"  Mode: <b>{mode}</b> | {status}\n\n"
        )

        # Buttons per topic
        keyboard.append([
            InlineKeyboardButton(f"Manage {topic_id}", callback_data=f"topic_manage:{topic_id}")
        ])

    markup = InlineKeyboardMarkup(keyboard)
    return await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


async def admin_manage_topic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    topic_id = int(query.data.split(":")[1])

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("""
            SELECT topic_name, mode, approved
            FROM topics WHERE topic_id=?
        """, (topic_id,))
        row = await cur.fetchone()

    if not row:
        return await query.edit_message_text("❌ Topic no longer exists.")

    name, mode, approved = row

    text = (
        f"🧵 <b>Manage Topic {topic_id}</b>\n"
        f"Name: {name}\n"
        f"Mode: <b>{mode}</b>\n"
        f"Status: {'🟢 Approved' if approved else '🔴 Pending'}"
    )

    keyboard = [
        [
            InlineKeyboardButton("Approve", callback_data=f"topic_approve:{topic_id}"),
            InlineKeyboardButton("Unapprove", callback_data=f"topic_unapprove:{topic_id}")
        ],
        [
            InlineKeyboardButton("Set Session Mode", callback_data=f"topic_mode:{topic_id}:session"),
        ],
        [
            InlineKeyboardButton("Set Links Mode", callback_data=f"topic_set_links:{topic_id}")
        ],
        [
            InlineKeyboardButton("Set Signout Topic", callback_data=f"topic_set_signout:{topic_id}")
        ]
    ]

    await query.edit_message_text(
        text, parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def admin_approve_topic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    topic_id = int(q.data.split(":")[1])

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("UPDATE topics SET approved=1 WHERE topic_id=?", (topic_id,))
        await db.commit()

    # remove reply markup to reflect approval
    await q.edit_message_reply_markup(None)

async def admin_unapprove_topic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    topic_id = int(q.data.split(":")[1])

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("UPDATE topics SET approved=0 WHERE topic_id=?", (topic_id,))
        await db.commit()

    # remove reply markup to reflect unapproval
    await q.edit_message_reply_markup(None)

async def admin_set_topic_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    _, topic_id, mode = q.data.split(":")

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("UPDATE topics SET mode=? WHERE topic_id=?", (mode, topic_id))
        await db.commit()

    await q.answer("Mode updated!")
    await q.edit_message_reply_markup(None)


async def admin_set_links_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    topic_id = q.data.split(":")[1]

    keyboard = []
    for n in [10, 15, 20, 25, 30, 40, 50]:
        keyboard.append([
            InlineKeyboardButton(f"{n} links", callback_data=f"topic_mode:{topic_id}:links:{n}")
        ])

    await q.edit_message_text(
        "Select required number of links:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def admin_confirm_links_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    parts = q.data.split(":")
    topic_id = parts[1]
    n = parts[3]

    mode = f"links:{n}"

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("UPDATE topics SET mode=? WHERE topic_id=?", (mode, topic_id))
        await db.commit()
    await q.answer(f"Mode set to links:{n}")
    await q.edit_message_reply_markup(None)

async def admin_set_signout_topic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    topic_id = int(q.data.split(":")[1])

    # Save signout topic
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("""
            UPDATE topics 
            SET signout_topic_id=?
            WHERE topic_id=?
        """, (topic_id, topic_id))
        await db.commit()

    await q.answer("Signout topic assigned!")
    await q.edit_message_reply_markup(None)


async def cmd_settopicname(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    if len(context.args) < 2:
        return await update.message.reply_text("Usage: /settopicname <topic-id> <new-name>")

    topic_id = int(context.args[0])
    name = " ".join(context.args[1:])
    await update_topic_name(chat.id, topic_id, name)

    await update.message.reply_text(f"✏️ Renamed topic {topic_id} to: {name}")


async def cmd_deletetopic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    if not context.args:
        return await update.message.reply_text("Usage: /deletetopic <topic-id>")

    topic_id = int(context.args[0])

    deleted = await delete_topic(chat.id, topic_id)

    if deleted:
        await update.message.reply_text(f"🗑 Topic {topic_id} deleted successfully.")
    else:
        await update.message.reply_text("⚠️ Topic not found for this group.")


async def delete_topic(group_id: int, topic_id: int):
    """Completely delete a topic and clean related data safely."""
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        
        # 1️⃣ Ensure topic exists and belongs to this group
        cur = await db.execute(
            "SELECT topic_id FROM topics WHERE topic_id=? AND group_id=?",
            (topic_id, group_id)
        )
        row = await cur.fetchone()
        if not row:
            return False  # topic does not exist for this group

        # 2️⃣ Delete reactions belonging to drops inside this topic
        await db.execute("""
            DELETE FROM reactions
            WHERE drop_id IN (
                SELECT id FROM drops WHERE topic_id=?
            )
        """, (topic_id,))

        # 3️⃣ Delete drops belonging to this topic
        await db.execute("DELETE FROM drops WHERE topic_id=?", (topic_id,))

        # 4️⃣ Remove topic
        await db.execute("DELETE FROM topics WHERE topic_id=?", (topic_id,))

        await db.commit()

    return True



async def handle_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = update.chat_member
    member = data.new_chat_member
    chat = update.effective_chat
    user = member.user

    if member.status not in ("member", "administrator"):
        return

    record = await get_active_defaulter(chat.id, user.id)
    if not record:
        return

    until_date = record["until_date"]
    permissions = ChatPermissions(can_send_messages=False)

    try:
        await context.bot.restrict_chat_member(
            chat_id=chat.id,
            user_id=user.id,
            permissions=permissions,
            until_date=until_date
        )
        await mark_defaulter_restricted(chat.id, user.id)
        await context.bot.send_message(
            chat.id,
            f"🚫 {user.first_name} rejoined but is restricted until {until_date:%Y-%m-%d}."
        )
    except Exception as e:
        logger.error(f"Failed to re-restrict {user.id}: {e}")

async def cmd_leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    leaders = await get_leaderboard(10)
    text = "🏆 Top 10 Members 🏆\n\n"
    for rank, (tg_id, score) in enumerate(leaders, start=1):
        text += f"{rank}. {await get_user_display_name(context, tg_id)} — {score} pts\n"
    await update.message.reply_text(text)

async def cmd_userpoint(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin-only command to check a user's reputation points by TG ID.
    """
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    if not context.args:
        return await update.message.reply_text("Usage: /userpoint <tg_id>")

    try:
        tg_id = int(context.args[0])
    except ValueError:
        return await update.message.reply_text("⚠️ Invalid Telegram ID format.")

    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT score FROM reputation WHERE tg_id = ?", (tg_id,)) as cursor:
            row = await cursor.fetchone()

    display_name = await get_user_display_name(context, tg_id)

    if row:
        points = row[0]
        text = (
            f"🏅 <b>{display_name}</b> (<code>{tg_id}</code>)\n"
            f"💠 Reputation: <b>{points} points</b>"
        )
    else:
        text = (
            f"🏅 <b>{display_name}</b> (<code>{tg_id}</code>)\n"
            f"💠 No reputation record found."
        )

    await update.message.reply_text(text, parse_mode="HTML")

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    await update.message.reply_text("Welcome to *Engagement BOT*! I am the Mastermind I have my own rules(/rules)\n\n", parse_mode="Markdown")

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT COUNT(*) FROM pending_messages WHERE user_id=?", (user_id,))
        count = (await cur.fetchone())[0]
        if count > 0:
            await update.message.reply_text(f"You had *{count} pending message(s)* — sending now...", parse_mode="Markdown")
            
            cur = await db.execute("SELECT id, text, parse_mode FROM pending_messages WHERE user_id=? ORDER BY id ASC", (user_id,))
            messages = await cur.fetchall()
            for msg_id, text, parse_mode in messages:
                await safe_send_dm(context, user_id, text, parse_mode=parse_mode)  # Reuse safe_send_dm, but since started, it sends
                await asyncio.sleep(0.5)  # Anti-flood
                await db.execute("DELETE FROM pending_messages WHERE id=?", (msg_id,))
            await db.commit()

async def cmd_startsession(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # ✅ Only admins can start a session
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Only admins can start a session.")

    # ✅ Check group authorization before anything else
    if not await is_allowed_group(chat_id):
        await update.message.reply_text(
            "⚠️ This group is not authorized to use this bot.\n"
            "If you're an admin, use /approvegroup to register it."
        )
        return

    # ✅ Only in groups
    if chat.type not in ['group', 'supergroup']:
        return await update.message.reply_text("❌ This command must be used in a group.")

    # ✅ Register group if needed (store title & chat_id)
    await ensure_group_registered(chat_id, chat.title)

    # Check if session or signout is already active
    active_id = await get_active_session_id(chat_id)
    if active_id:
        return await update.message.reply_text("⚠️ A session is already active in this group. End it first with /endsession.")

    signout_active = await get_signout_active_session_id(chat_id)
    if signout_active:
        return await update.message.reply_text("⚠️ Signout period is active in this group. End it first with /stopsignout before starting a new session.")

    # Start new session
    session_id = await start_new_session(chat_id, chat.title)

    # Optional auto-end if minutes are specified
    if context.args:
        try:
            mins = int(context.args[0])
        except ValueError:
            mins = None
        if mins:
            async def auto_end_task(sid, minutes, chat_id):
                await asyncio.sleep(timedelta(minutes=minutes).total_seconds())
                await end_session_by_id(sid, chat_id)
                await start_signout(sid, chat_id)
                try:
                    await context.bot.send_message(
                        chat_id=chat_id,
                        text="📢 Session ended automatically. Signout started. Say 'done' to sign out and earn +10 rep."
                    )
                except Exception:
                    pass
                # Start reminders
                async with REMINDER_LOCK:
                    REMINDER_TASKS[chat_id] = asyncio.create_task(send_reminders(context, chat_id, sid))

            async with REMINDER_LOCK:
                REMINDER_TASKS.pop(chat_id, None)
            asyncio.create_task(auto_end_task(session_id, mins, chat_id))

            message = await context.bot.send_message(chat_id=chat_id, text="📢 Session started! Drop your X links now.")
            async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                await db.execute(
                    "UPDATE sessions SET start_message_id=? WHERE id=? AND chat_id=?",
                    (message.message_id, session_id, chat_id)
                )
                await db.commit()
            await record_session_message(session_id, chat_id, message.message_id)
            await record_session_message(session_id, chat_id, update.message.message_id)
            return await update.message.reply_text(f"✅ Session started and will auto-end in {mins} minutes. Start dropping links!")

    # Normal session start
    message = await context.bot.send_message(chat_id=chat_id, text="📢 Session started! Drop your X links now.")
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute(
            "UPDATE sessions SET start_message_id=? WHERE id=? AND chat_id=?",
            (message.message_id, session_id, chat_id)
        )
        await db.commit()
    await record_session_message(session_id, chat_id, message.message_id)
    await record_session_message(session_id, chat_id, update.message.message_id)
    await update.message.reply_text("✅ Session started ✅")

async def cmd_endsession(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Only admins can end a session.")
    if chat.type not in ['group', 'supergroup']:
        return await update.message.reply_text("❌ This command must be used in a group.")
    active_id = await get_active_session_id(chat_id)
    if not active_id:
        return await update.message.reply_text("⚠️ No active session to end in this group.")
    # End session and start signout
    await end_session_by_id(active_id, chat_id)
    await start_signout(active_id, chat_id)
    # start reminder task
    async with REMINDER_LOCK:
        if chat_id in REMINDER_TASKS:
            try:
                REMINDER_TASKS[chat_id].cancel()
            except Exception:
                pass
        REMINDER_TASKS[chat_id] = asyncio.create_task(send_reminders(context, chat_id, active_id))
    message = await context.bot.send_message(chat_id=chat_id, text="📢 Session ended. Signout period started! Say 'done' to sign out and earn +10 rep.")
    await record_session_message(active_id, chat_id, message.message_id)
    await update.message.reply_text("✅ Session ended and signout period started automatically.")

async def cmd_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Shows a summary of the relevant session:
    - current session if active
    - signout period if ongoing
    - last concluded session otherwise
    """
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # Group-only restriction
    if chat.type not in ['group', 'supergroup']:
        return await update.message.reply_text(
            "❌ This command must be used in a group to view that group's session summary."
        )

    # Get relevant session (active → signout → last concluded)
    session_id, session_type = await get_relevant_session(chat_id)
    if not session_id:
        return await update.message.reply_text("⚠️ No session found in this group.")

    # Fetch summary data
    total, done_count, defaulters_count = await session_summary(session_id, chat_id)

    # Build message
    msg = (
        f"📊 Session Summary ({session_type.capitalize()})\n"
        f"Group: {chat.title} (ID {chat_id})\n"
        f"Session ID: {session_id}\n\n"
        f"🔗 Links Dropped: {total}\n"
        f"✅ Done: {done_count}\n"
        f"❌ Defaulters: {defaulters_count}"
    )

    await update.message.reply_text(msg)

async def cmd_getdroplist(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Shows all users who dropped links (X usernames) for the relevant session.
    Uses:
    - current session if active
    - signout period if ongoing
    - last concluded session otherwise
    """
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # Admin check
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    # Group check
    if chat.type not in ['group', 'supergroup']:
        return await update.message.reply_text("❌ This command must be used in a group.")

    # Get relevant session
    session_id, session_type = await get_relevant_session(chat_id)
    if not session_id:
        return await update.message.reply_text("⚠️ No active or concluded session found in this group.")

    # Fetch droppers
    droppers = await get_all_droppers(session_id, chat_id)
    if not droppers:
        return await update.message.reply_text(f"No drops yet in this {session_type}.")

    # Build list
    lines = []
    for tg_id, tg_username, x_username in droppers:
        tg_display = await get_user_display_name(context, tg_id)
        # Prepend @ if username exists
        if tg_username:
            tg_display = f"@{tg_display}"
        x_display = x_username or "N/A"
        lines.append(f"{x_display} — {tg_display}")

    # Send message
    text = (
        f"📋 Dropped X usernames ({session_type})\n"
        f"Group: {chat.title} (ID {chat_id})\n\n" + "\n".join(lines)
    )
    await update.message.reply_text(text[:4000])
    
# ----------------------------
# Message Handler for X drops
# ----------------------------
async def handle_drop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Basic guards
    if not update.message:
        return
    if not update.message.text:
        return

    chat = update.effective_chat
    if not chat:
        return
    chat_id = chat.id
    user = update.effective_user

    text = update.message.text.strip()

    # Use your existing regex / extractor
    match = X_LINK_RE.search(text)
    if not match:
        return  # not an X/twitter link

    # Only record drops during an active session for this group
    session_id = await get_active_session_id(chat_id)
    if not session_id:
        # Optionally notify user: await update.message.reply_text("No active session right now.")
        return

    # Extract username / tweet id using your existing helper
    res = extract_x_from_link(text)
    if not res:
        return
    x_username, tweet_id = res

    # Ensure user mapping exists (your DB has xid_map). This is optional but helpful:
    try:
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            await db.execute(
                "INSERT OR IGNORE INTO xid_map (tg_id, tg_username, x_username) VALUES (?,?,?)",
                (user.id, user.username or "", x_username)
            )
            await db.commit()
    except Exception as e:
        logger.error(f"Failed to upsert xid_map for {user.id}: {e}")
        try:
            await update.message.delete()
        except:
            pass
        await safe_send_dm(context, user.id, "❌ Failed to register your X ID. Please try dropping the link again.", group_id=chat_id)
        return

    # Add the drop (record message_id so you can delete it later)
    try:
        await add_drop(session_id, chat_id, user.id, user.username or "", x_username, text, update.message.message_id)
        # Also record this message as part of the session (for /clearsession)
        try:
            await record_session_message(session_id, chat_id, update.message.message_id)
        except Exception:
            pass
    except Exception:
        pass

async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    # ✅ Changed to last concluded session
    session_id = await get_last_concluded_session_id(chat_id)
    if not session_id:
        return await update.message.reply_text("⚠️ No concluded session to export in this group.")

    filename = f"engagement_session_{chat_id}_{session_id}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.csv"
    rows = [["TG ID", "TG Username", "X Username", "Link", "Timestamp"]]

    drops = await get_drops_by_session(session_id, chat_id)
    for tg_id, tg_username, x_username, link, timestamp in drops:
        rows.append([tg_id, tg_username, x_username, link, timestamp])

    try:
        with open(filename, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerows(rows)

        with open(filename, "rb") as fh:
            await context.bot.send_document(chat_id=user.id, document=fh, filename=filename)

        await update.message.reply_text("✅ Export sent to your DM.")

    except Exception as e:
        logger.error(f"Failed to export/send CSV: {e}")
        await update.message.reply_text(f"❌ Failed to send export: {e}")

async def cmd_points(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    score = await get_reputation(user.id)
    await update.message.reply_text(f"Your reputation score: {score} pts")


async def cmd_mydrops(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    tg_id = user.id
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT session_id, chat_id, x_username, link, timestamp FROM drops WHERE tg_id=? ORDER BY timestamp DESC", (tg_id,))
        drops = await cur.fetchall()
    if not drops:
        return await update.message.reply_text("You have no drops recorded.")
    lines = ["Your drops across groups:"]
    defaulting = 0
    for session_id, chat_id, x_username, link, ts in drops:
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur = await db.execute("SELECT COUNT(*) FROM done WHERE session_id=? AND chat_id=? AND tg_id=?", (session_id, chat_id, tg_id))
            row_done = await cur.fetchone()
            signed_out = row_done[0] > 0
            cur = await db.execute("SELECT title FROM groups WHERE chat_id=?", (chat_id,))
            g = await cur.fetchone()
            gtitle = g[0] if g else str(chat_id)
        status = "Signed out" if signed_out else "Defaulting"
        if not signed_out:
            defaulting += 1
        lines.append(f"- Group: {gtitle} (ID: {chat_id}) | Session: {session_id} | {status} | {x_username} | {link}")
    score = await get_reputation(tg_id)
    lines.append(f"\nTotal drops: {len(drops)} | Currently defaulting: {defaulting} | Your score: {score}")
    await update.message.reply_text("\n".join(lines[:4000]))


async def cmd_myxid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT x_username, pending_x FROM xid_map WHERE tg_id=?", (user.id,))
        row = await cur.fetchone()
        
        # If user doesn't exist or has no registered X ID yet
        if not row or not row[0]:
            return await update.message.reply_text(
                "You don't have a registered X ID yet. Drop a link once to register automatically."
            )

        x_username, pending = row
        msg = f"Your X ID: @{x_username.lstrip('@')}"  # always show current/active X ID

        # Show pending change if it exists
        if pending:
            msg += f"\nPending change request: @{pending.lstrip('@')} (awaiting admin approval)"

        await update.message.reply_text(msg)

async def cmd_changexid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    # 🔥 NEW: BLOCK BANNED USERS
    if await is_banned(user.id):
        return await update.message.reply_text(
            "❌ **BANNED**: You cannot request X ID changes.\n\n"
            "🚫 Contact admin to appeal ban first."
        )
    if not context.args:
        return await update.message.reply_text("Usage: /changexid <new_x_username>")
    new_x = context.args[0].strip().lstrip("@")
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT tg_id FROM xid_map WHERE tg_id=?", (user.id,))
        exists = await cur.fetchone()
        if not exists:
            await db.execute("INSERT OR REPLACE INTO xid_map (tg_id, tg_username, x_username, pending_x) VALUES (?,?,?,?)", (user.id, user.username or "", None, f"@{new_x}"))  # Added '@' for consistency
        else:
            await db.execute("UPDATE xid_map SET pending_x=? WHERE tg_id=?", (f"@{new_x}", user.id))  # Added '@' for consistency
        await db.commit()
    await update.message.reply_text(f"Your change request to '@{new_x}' has been recorded and awaits admin approval. Your TG ID: {user.id}")  # Updated feedback with '@'

async def cmd_approve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if not context.args:
        return await update.message.reply_text("Usage: /approve <tg_id>")
    try:
        tg_target = int(context.args[0])
    except ValueError:
        return await update.message.reply_text("Please provide a valid numeric TG ID.")
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT pending_x FROM xid_map WHERE tg_id=?", (tg_target,))
        row = await cur.fetchone()
        if not row or not row[0]:
            return await update.message.reply_text("No pending change found for that TG ID.")
        pending = row[0]
        await db.execute("UPDATE xid_map SET x_username=?, pending_x=NULL WHERE tg_id=?", (f"@{pending}", tg_target))
        await db.commit()
    await update.message.reply_text(f"✅ Approved X ID change for {tg_target} => {pending}")
    await safe_send_dm(context, tg_target, f"✅ Your X ID change request has been approved! Your new X ID is: {pending}")

async def cmd_unapprove(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if not context.args:
        return await update.message.reply_text("Usage: /unapprove <tg_id>")
    try:
        tg_target = int(context.args[0])
    except ValueError:
        return await update.message.reply_text("Please provide a valid numeric TG ID.")
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT pending_x FROM xid_map WHERE tg_id=?", (tg_target,))
        row = await cur.fetchone()
        if not row or not row[0]:
            return await update.message.reply_text("No pending change found for that TG ID.")
        pending = row[0]
        await db.execute("UPDATE xid_map SET pending_x=NULL WHERE tg_id=?", (tg_target,))
        await db.commit()
    await update.message.reply_text(f"✅ Denied X ID change for {tg_target} (was: {pending})")
    await safe_send_dm(context, tg_target, f"❌ Your X ID change request to '{pending}' has been denied. Your X ID remains unchanged.")

async def cmd_audit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Shows audit report for the relevant session:
    - current session active → audit current
    - signout ongoing → audit signout
    - last concluded session otherwise
    """
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if chat.type not in ['group', 'supergroup']:
        return await update.message.reply_text("❌ This command must be used in a group.")

    session_id, session_type = await get_relevant_session(chat_id)
    if not session_id:
        return await update.message.reply_text("⚠️ No active or concluded session found for this group.")

    droppers = await get_all_droppers(session_id, chat_id)
    done = await get_done_users(session_id, chat_id)

    done_ids = {row[0] for row in done}
    droppers_ids = {row[0] for row in droppers}
    defaulters = droppers_ids - done_ids
    signed_out = [row for row in done]

    # Build message
    lines = [f"Audit Report ({session_type}):", "\nSigned-out users:"]
    if signed_out:
        for row in signed_out:
            tg_id = row[0]
            tg_username = row[1] if len(row) > 1 else None
            display_name = await get_user_display_name(context, tg_id)
            if tg_username:
                lines.append(f"- @{display_name} ({tg_id})")
            else:
                lines.append(f"- {display_name} ({tg_id})")
    else:
        lines.append("- None")

    lines.append("\nDefaulters (dropped but didn't sign out):")
    if defaulters:
        for row in droppers:
            tg_id = row[0]
            tg_username = row[1] if len(row) > 1 else None
            if tg_id in defaulters:
                display_name = await get_user_display_name(context, tg_id)
                if tg_username:
                    lines.append(f"- @{display_name} ({tg_id})")
                else:
                    lines.append(f"- {display_name} ({tg_id})")
    else:
        lines.append("- None")

    await update.message.reply_text("\n".join(lines)[:4000])

async def cmd_signout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if chat.type not in ['group', 'supergroup']:
        return await update.message.reply_text("❌ This command must be used in a group.")
    # Check if there's an active session and end it first
    active_session_id = await get_active_session_id(chat_id)
    if active_session_id:
        await end_session_by_id(active_session_id, chat_id)
        await start_signout(active_session_id, chat_id)
        # Start reminders for the newly started signout
        REMINDER_TASKS[chat_id] = asyncio.create_task(send_reminders(context, chat_id, active_session_id))
        message = await context.bot.send_message(chat_id=chat_id, text="📢 Session ended and signout period started! Say 'done' to sign out and earn +10 rep.")
        await record_session_message(active_session_id, chat_id, message.message_id)
        await update.message.reply_text("✅ Active session ended and signout period started automatically.")
        return
    # If no active session, proceed with last concluded session
    last_id = await get_last_concluded_session_id(chat_id)
    if not last_id:
        return await update.message.reply_text("⚠️ No concluded session to start signout for in this group.")
    active_signout = await get_signout_active_session_id(chat_id)
    if active_signout:
        return await update.message.reply_text("⚠️ Signout period is already active in this group.")
    await start_signout(last_id, chat_id)
    # Optional auto-end
    if context.args:
        try:
            mins = int(context.args[0])
        except ValueError:
            mins = None
        if mins:
            async def auto_end_signout(sid, minutes, chat_id_local):
                await asyncio.sleep(timedelta(minutes=minutes).total_seconds())
                await end_signout(sid, chat_id_local)
                # Cancel reminders
                task = REMINDER_TASKS.pop(chat_id_local, None)
                if task:
                    try:
                        task.cancel()
                    except Exception:
                        pass
                # Apply penalties
                droppers = await get_all_droppers(sid, chat_id_local)
                done = await get_done_users(sid, chat_id_local)
                done_ids = {row[0] for row in done}
                droppers_ids = {row[0] for row in droppers}
                defaulters = droppers_ids - done_ids
                for dg in defaulters:
                    await increment_reputation(dg, -10, context=None)
                # Notify the group
                try:
                    await context.bot.send_message(chat_id=chat_id_local, text="📢 Signout ended automatically. Defaulters penalized -10 rep.")
                except Exception:
                    pass
            REMINDER_TASKS[chat_id] = asyncio.create_task(send_reminders(context, chat_id, last_id))
            asyncio.create_task(auto_end_signout(last_id, mins, chat_id))
            message = await context.bot.send_message(chat_id=chat_id, text="📢 Signout period started! Say 'done' to sign out and earn +10 rep.")
            await record_session_message(last_id, chat_id, message.message_id)
            return await update.message.reply_text(f"✅ Signout started and will auto-end in {mins} minutes.")
    REMINDER_TASKS[chat_id] = asyncio.create_task(send_reminders(context, chat_id, last_id))
    message = await context.bot.send_message(chat_id=chat_id, text="📢 Signout period started! Say 'done' to sign out and earn +10 rep.")
    await record_session_message(last_id, chat_id, message.message_id)
    await update.message.reply_text("✅ Signout period started for last session. Use /stopsignout to end it.")

async def cmd_stopsignout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    active_signout = await get_signout_active_session_id(chat_id)
    if not active_signout:
        return await update.message.reply_text("⚠️ No active signout period to end in this group.")
    # cancel reminder
    task = REMINDER_TASKS.pop(chat_id, None)
    if task:
        try:
            task.cancel()
        except Exception:
            pass
    await end_signout(active_signout, chat_id)
    # apply penalties to defaulters
    droppers = await get_all_droppers(active_signout, chat_id)
    done = await get_done_users(active_signout, chat_id)
    done_ids = {row[0] for row in done}
    droppers_ids = {row[0] for row in droppers}
    defaulters = droppers_ids - done_ids
    for dg in defaulters:
        await increment_reputation(dg, -10, context=None)
    message = await context.bot.send_message(chat_id=chat_id, text="📢 Signout ended. Defaulters penalized -10 rep.")
    await record_session_message(active_signout, chat_id, message.message_id)
    await update.message.reply_text(f"✅ Signout period ended. Penalties applied to {len(defaulters)} defaulters.")

async def cmd_multiplelinks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    last_id = await get_active_session_id(chat_id) or await get_last_concluded_session_id(chat_id)
    if not last_id:
        return await update.message.reply_text("⚠️ No concluded session in this group.")
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT tg_id, tg_username, COUNT(*) as drop_count FROM drops WHERE session_id=? AND chat_id=? GROUP BY tg_id HAVING drop_count > 1", (last_id, chat_id))
        multiples = await cur.fetchall()
    if not multiples:
        return await update.message.reply_text("No users with multiple drops in last session.")
    lines = []
    for tg_id, tg_username, count in multiples:
        lines.append(f"- @{tg_username} ({tg_id}): {count} drops")
    await update.message.reply_text("Users with multiple drops in last session:\n\n" + "\n".join(lines))


# --- Helper DB Functions ---
async def save_defaulter_record(chat_id, user_id, until_date, reason, restricted=False):
    """Save a record of a defaulter and ban info."""
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("""
            INSERT OR REPLACE INTO defaulter_bans (chat_id, user_id, until_date, restricted, reason)
            VALUES (?, ?, ?, ?, ?)
        """, (chat_id, user_id, until_date.isoformat(), int(restricted), reason))
        await db.commit()

# --- Missing Functions Added Here ---
async def get_active_defaulter(chat_id, user_id):
    """Check if a user has an active defaulter ban."""
    async with aiosqlite.connect(DB_FILE) as db:
        cur = await db.execute(
            "SELECT until_date, restricted, reason FROM defaulter_bans WHERE chat_id = ? AND user_id = ? AND until_date > datetime('now')",
            (chat_id, user_id)
        )
        row = await cur.fetchone()
        if row:
            return {
                "until_date": datetime.fromisoformat(row[0]),
                "restricted": bool(row[1]),
                "reason": row[2]
            }
        return None

async def mark_defaulter_restricted(chat_id, user_id):
    """Mark a defaulter as restricted after rejoin."""
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute(
            "UPDATE defaulter_bans SET restricted = TRUE WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id)
        )
        await db.commit()

# --- Main Command ---

async def cmd_bandefaulters(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    if not context.args:
        return await update.message.reply_text("Usage: /bandefaulters <duration> (e.g., 7d)")

    duration_str = context.args[0].strip().lower()
    if not duration_str.endswith("d"):
        return await update.message.reply_text("Duration must be in days, e.g., '7d'.")

    try:
        days = int(duration_str[:-1])
        if days <= 0:
            raise ValueError
    except ValueError:
        return await update.message.reply_text("Please provide a valid positive number of days (e.g., '7d').")

    last_session_id = await get_last_concluded_session_id(chat_id)
    if not last_session_id:
        return await update.message.reply_text("⚠️ No concluded session to identify defaulters.")

    droppers = await get_all_droppers(last_session_id, chat_id)
    done = await get_done_users(last_session_id, chat_id)

    done_ids = {row[0] for row in done}
    droppers_ids = {row[0] for row in droppers}
    defaulters = droppers_ids - done_ids

    if not defaulters:
        return await update.message.reply_text("✅ No defaulters found in the last concluded session.")

    until_date = datetime.now(timezone.utc) + timedelta(days=days)
    restricted_count = 0
    failed_count = 0

    permissions = ChatPermissions(can_send_messages=False)

    for tg_id in defaulters:
        # 🚫 Skip admins — never ban them
        if is_admin(tg_id):
            continue

        try:
            member = await context.bot.get_chat_member(chat_id, tg_id)

            # 🚫 Skip users who left or were kicked
            if member.status in ("left", "kicked"):
                continue

            # Restrict the user
            await context.bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=tg_id,
                permissions=permissions,
                until_date=until_date
            )

            # Record restriction
            await save_defaulter_record(
                chat_id, tg_id, until_date, reason="Session defaulter", restricted=True
            )

            restricted_count += 1

            # ✅ Send Safe DM notification
            await safe_send_dm(
                context,
                tg_id,
                f"🚫 You have been restricted in the group *{chat.title}* for {days} day(s) for being a defaulter.",
                group_id=chat_id
            )

        except Exception as e:
            # ✅ Don’t count “user not found” or similar
            if any(err in str(e).lower() for err in ["user not found", "not participant", "kicked", "left"]):
                continue
            failed_count += 1
            logger.warning(f"Failed to restrict {tg_id}: {e}")

    msg = f"✅ Restricted {restricted_count} defaulter(s) for {days} day(s)."
    if failed_count:
        msg += f" ⚠️ Failed to restrict {failed_count} (likely left or bot lacks permission)."

    await update.message.reply_text(msg)

async def cmd_resetdata(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    chat = update.effective_chat
    if chat and chat.type in ['group', 'supergroup']:
        chat_id = chat.id
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            await db.execute("DELETE FROM drops WHERE chat_id=?", (chat_id,))
            await db.execute("DELETE FROM done WHERE chat_id=?", (chat_id,))
            await db.execute("DELETE FROM sessions WHERE chat_id=?", (chat_id,))
            await db.execute("DELETE FROM session_messages WHERE chat_id=?", (chat_id,))
            await db.commit()
        return await update.message.reply_text("✅ Session data reset for this group. TG↔X mapping and reputation preserved.")
    if context.args:
        try:
            target_chat = int(context.args[0])
        except ValueError:
            return await update.message.reply_text("In DM: provide a valid numeric chat_id to reset, e.g., /resetdata <chat_id>")
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            await db.execute("DELETE FROM drops WHERE chat_id=?", (target_chat,))
            await db.execute("DELETE FROM done WHERE chat_id=?", (target_chat,))
            await db.execute("DELETE FROM sessions WHERE chat_id=?", (target_chat,))
            await db.execute("DELETE FROM session_messages WHERE chat_id=?", (target_chat,))
            await db.commit()
        return await update.message.reply_text(f"✅ Session data reset for group {target_chat}.")
    return await update.message.reply_text("Usage: run this command in a group to reset that group's session data, or in DM with /resetdata <chat_id>.")


async def cmd_clearsession(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id if chat else None
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if chat_id is None or chat.type not in ['group', 'supergroup']:
        return await update.message.reply_text("❌ This command must be used in a group.")
    last_id = await get_last_concluded_session_id(chat_id)
    if not last_id:
        return await update.message.reply_text("⚠️ No concluded session in this group to clear.")
    # Send confirmation message as standalone (not reply)
    confirmation_msg = await context.bot.send_message(chat_id=chat_id, text="Session has been cleared.")
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        # collect message ids from drops and session_messages
        cur = await db.execute("SELECT message_id FROM drops WHERE session_id=? AND chat_id=? AND message_id IS NOT NULL", (last_id, chat_id))
        drop_msgs = await cur.fetchall()
        cur = await db.execute("SELECT message_id FROM session_messages WHERE session_id=? AND chat_id=?", (last_id, chat_id))
        sess_msgs = await cur.fetchall()
        msg_ids = set()
        for r in drop_msgs:
            if r and r[0]:
                msg_ids.add(r[0])
        for r in sess_msgs:
            if r and r[0]:
                msg_ids.add(r[0])
        # delete messages (best-effort), excluding the confirmation message
        for mid in msg_ids:
            if mid != confirmation_msg.message_id:
                try:
                    await context.bot.delete_message(chat_id=chat_id, message_id=mid)
                except Exception:
                    pass
        # delete start message if present
        cur = await db.execute("SELECT start_message_id FROM sessions WHERE id=? AND chat_id=?", (last_id, chat_id))
        r = await cur.fetchone()
        if r and r[0] and r[0] != confirmation_msg.message_id:
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=r[0])
            except Exception:
                pass
        # remove DB entries for this session
        await db.execute("DELETE FROM drops WHERE session_id=? AND chat_id=?", (last_id, chat_id))
        await db.execute("DELETE FROM done WHERE session_id=? AND chat_id=?", (last_id, chat_id))
        await db.execute("DELETE FROM session_messages WHERE session_id=? AND chat_id=?", (last_id, chat_id))
        # Note: Do not delete the session itself, just clear its data
        await db.commit()
        # Also delete the confirmation message
        msg_ids.add(confirmation_msg.message_id)
    # Delete the command message
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=update.message.message_id)
    except Exception:
        pass

async def cmd_viewpending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT tg_id, tg_username, pending_x FROM xid_map WHERE pending_x IS NOT NULL")
        pendings = await cur.fetchall()
    if not pendings:
        return await update.message.reply_text("No pending X ID changes.")
    lines = ["Pending X ID changes:"]
    for tg_id, tg_username, pending in pendings:
        lines.append(f"- {tg_id} (@{tg_username}): {pending}")
    await update.message.reply_text("\n".join(lines))

async def cmd_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # Admin check
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    # Argument validation
    if not context.args:
        return await update.message.reply_text("Usage: /unban <tg_id>")

    try:
        tg_target = int(context.args[0])
    except ValueError:
        return await update.message.reply_text("Please provide a valid numeric TG ID.")

    # Remove from DB
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("DELETE FROM banned WHERE tg_id=?", (tg_target,))
        await db.commit()

    try:
        # ✅ Updated ChatPermissions for latest Telegram Bot API
        permissions = ChatPermissions(
            can_send_messages=True,
            can_send_audios=False,
            can_send_documents=True,
            can_send_photos=True,
            can_send_videos=True,
            can_send_video_notes=False,
            can_send_voice_notes=False,
            can_send_polls=False,
            can_send_other_messages=True,
            can_add_web_page_previews=False,
            can_invite_users=False,
            can_pin_messages=False,
            can_manage_topics=False
        )

        # ✅ Lift restriction / re-enable all permissions
        await context.bot.restrict_chat_member(
            chat_id=chat_id,
            user_id=tg_target,
            permissions=permissions
        )

        # Notify user via DM
        await safe_send_dm(
            context,
            tg_target,
            f"✅ You have been unbanned in the group '{chat.title}'. You can now participate again.",
            group_id=chat_id
        )

        await update.message.reply_text(f"✅ Successfully unbanned {tg_target} and restored permissions.")

    except Exception as e:
        logger.error(f"Failed to lift restrictions for user {tg_target}: {e}")
        await update.message.reply_text(
            f"✅ Unbanned {tg_target} in database, but failed to lift restrictions in Telegram: {e}"
        )

async def cmd_notify(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    if not context.args:
        return await update.message.reply_text("Usage: /notify <message>")

    message = " ".join(context.args)

    last_id = await get_last_concluded_session_id(chat_id)
    if not last_id:
        return await update.message.reply_text("⚠️ No concluded session in this group.")

    droppers = await get_all_droppers(last_id, chat_id)
    sent_count = 0
    failed_count = 0

    for tg_id, _, _ in droppers:
        success = await safe_send_dm(context, tg_id, message, group_id=chat_id)
        if success:
            sent_count += 1
        else:
            failed_count += 1

    await update.message.reply_text(f"✅ Sent to {sent_count} droppers. Failed: {failed_count}.")

async def cmd_sessionhistory(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    # Must be used in a group
    if chat.type not in ["group", "supergroup"]:
        return await update.message.reply_text("This command can only be used in groups.")

    if not is_admin(user.id):
        return await update.message.reply_text("Admin only.")

    chat_id = chat.id

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute(
            """
            SELECT 
                s.id, 
                s.start_time, 
                s.end_time, 
                s.signout_active,
                g.title
            FROM sessions s
            LEFT JOIN groups g ON s.chat_id = g.chat_id
            WHERE s.chat_id = ?
            ORDER BY s.id DESC
            LIMIT 20
            """,
            (chat_id,)
        )
        sessions = await cur.fetchall()

    if not sessions:
        return await update.message.reply_text("No sessions found for this group.")

    lines = [f"*Session History for `{chat_id}`*"]
    lines.append(f"Group: *{chat.title or 'Unknown'}*")
    lines.append("")  # blank line

    for sid, start, end, signout_active, group_title in sessions:
        start_str = start[:19].replace("T", " ") if start else "?"
        end_str = end[:19].replace("T", " ") if end else "Active"
        status = "Ended" if end else "Running"
        signout = " (Sign-out active)" if signout_active else ""

        lines.append(
            f"• `#{sid}` | {start_str} → {end_str}\n"
            f"  └ {status}{signout}"
        )

    await update.message.reply_text(
        "\n".join(lines),
        parse_mode=ParseMode.MARKDOWN_V2,
        disable_web_page_preview=True
    )

async def cmd_kickdefaulters(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # ✅ Admin-only protection
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    # ✅ Get the most recent concluded session
    last_session_id = await get_last_concluded_session_id(chat_id)
    if not last_session_id:
        return await update.message.reply_text("⚠️ No concluded session to identify defaulters.")

    # ✅ Identify defaulters
    droppers = await get_all_droppers(last_session_id, chat_id)
    done = await get_done_users(last_session_id, chat_id)
    done_ids = {row[0] for row in done}
    droppers_ids = {row[0] for row in droppers}
    defaulters = droppers_ids - done_ids

    if not defaulters:
        return await update.message.reply_text("✅ No defaulters found in the last concluded session.")

    kicked_count = 0
    failed_count = 0

    for tg_id in defaulters:
        try:
            member = await context.bot.get_chat_member(chat_id, tg_id)

            # 🚫 Skip admins and group creator
            if member.status in ("administrator", "creator"):
                logger.info(f"Skipped admin/creator {tg_id}")
                continue

            # 🚫 Kick user (ban only — no unban)
            await context.bot.ban_chat_member(chat_id=chat_id, user_id=tg_id)
            kicked_count += 1

            # 💬 Notify user via DM
            await safe_send_dm(
                context,
                tg_id,
                f"🚫 You’ve been removed from {chat.title} for being a defaulter.\n\n"
                "You can contact an admin if you believe this was a mistake.",
                group_id=chat_id
            )

        except Forbidden as e:
            logger.warning(f"Bot lacks permission to kick {tg_id}: {e}")
            failed_count += 1
        except BadRequest as e:
            # User might have already left
            if "user not found" in str(e).lower() or "chat not found" in str(e).lower():
                logger.info(f"Skipped missing user {tg_id}")
                continue
            logger.error(f"BadRequest while kicking {tg_id}: {e}")
            failed_count += 1
        except Exception as e:
            logger.error(f"Unexpected error while kicking {tg_id}: {e}")
            failed_count += 1

    # ✅ Final Summary Message
    msg = f"✅ Kicked {kicked_count} defaulter(s)."
    if failed_count:
        msg += f" ⚠️ Failed to kick {failed_count} (possibly already left or insufficient bot rights)."

    await update.message.reply_text(msg)

async def cmd_warnuser(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if len(context.args) < 2:
        return await update.message.reply_text("Usage: /warnuser <tg_id> <message>")
    try:
        tg_target = int(context.args[0])
    except ValueError:
        return await update.message.reply_text("Please provide a valid numeric TG ID.")
    message = " ".join(context.args[1:])
    success = await safe_send_dm(context, tg_target, f"⚠️ Warning from admin: {message}", group_id=update.effective_chat.id if update.effective_chat else None)
    if success:
        await update.message.reply_text(f"✅ Warning sent to {tg_target}.")
    else:
        await update.message.reply_text("❌ Failed to send warning: User has not started the bot or has blocked it.")

async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT COUNT(*) FROM sessions")
        total_sessions = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COUNT(*) FROM drops")
        total_drops = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COUNT(*) FROM done")
        total_done = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COUNT(*) FROM xid_map")
        total_users = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COUNT(*) FROM reputation WHERE score != 0")
        active_users = (await cur.fetchone())[0]
    msg = f"📊 Bot Stats:\n\nTotal Sessions: {total_sessions}\nTotal Drops: {total_drops}\nTotal Signouts: {total_done}\nRegistered Users: {total_users}\nUsers with Reputation: {active_users}"
    await update.message.reply_text(msg)

async def cmd_setreminder(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat_id = update.effective_chat.id
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if not context.args:
        async with aiosqlite.connect(DB_FILE) as db:
            cur = await db.execute("SELECT reminder_interval FROM group_settings WHERE chat_id=?", (chat_id,))
            row = await cur.fetchone()
            mins = row[0] if row else 10
        return await update.message.reply_text(f"Current reminder interval: {mins} minutes.\nUsage: /setreminder <minutes>")
    try:
        mins = int(context.args[0])
        if mins <= 0:
            raise ValueError
        async with aiosqlite.connect(DB_FILE) as db:
            await db.execute("INSERT OR REPLACE INTO group_settings (chat_id, reminder_interval) VALUES (?, ?)", (chat_id, mins))
            await db.commit()
        await update.message.reply_text(f"✅ Reminder interval set to {mins} minutes for this group.")
    except ValueError:
        await update.message.reply_text("Please provide a positive integer for minutes.")

async def cmd_addpoints(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if len(context.args) != 2:
        return await update.message.reply_text("Usage: /addpoints <tg_id> <points>")
    try:
        tg_target = int(context.args[0])
        points = int(context.args[1])
    except ValueError:
        return await update.message.reply_text("Please provide valid numeric TG ID and points.")
    await increment_reputation(tg_target, points, context=context, chat_id=update.effective_chat.id if update.effective_chat else None, reason="admin")
    await update.message.reply_text(f"✅ Added {points} points to user {tg_target}.")

async def cmd_defaulters(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Lists defaulters for the relevant session:
    - Uses signout period if active
    - Otherwise uses last concluded session
    """
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # --- Admin / group checks ---
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if chat.type not in ['group', 'supergroup']:
        return await update.message.reply_text("❌ This command must be used in a group.")

    # --- Prefer signout-active session, else last concluded ---
    session_id = await get_signout_active_session_id(chat_id)
    session_type = "signout period"
    if not session_id:
        session_id = await get_last_concluded_session_id(chat_id)
        session_type = "last concluded session"

    if not session_id:
        return await update.message.reply_text("⚠️ No relevant session found in this group.")

    # --- Fetch droppers & done users ---
    droppers = await get_all_droppers(session_id, chat_id) or []
    done = await get_done_users(session_id, chat_id) or []

    if not droppers:
        return await update.message.reply_text(f"No drops found in this {session_type}.")

    # --- Compare IDs ---
    done_ids = {row[0] for row in done}
    droppers_ids = {row[0] for row in droppers}
    defaulters = droppers_ids - done_ids

    if not defaulters:
        return await update.message.reply_text(f"✅ No defaulters in this {session_type}.")

    # --- Build output ---
    lines = [f"❌ Defaulters ({session_type} - Session ID: {session_id}):"]
    for row in droppers:
        # Handle both (tg_id, tg_username, x_username) or (tg_id, tg_username)
        tg_id = row[0]
        tg_username = row[1] if len(row) > 1 else None

        if tg_id in defaulters:
            display = await get_user_display_name(context, tg_id)
            if tg_username:
                # Has Telegram username
                lines.append(f"- @{tg_username} ({tg_id})")
            else:
                # No username — fallback
                lines.append(f"- {display}.{tg_id}" if not display.startswith("user.") else f"- {display}")

    # --- Send final report ---
    await update.message.reply_text("\n".join(lines)[:4000])

async def cmd_banuser(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Mutes (restricts) a user in the group. Usage:
    /banuser <tg_id> [days]
    Example: /banuser 123456 3d → Mute for 3 days
             /banuser 123456 → Mute permanently
    Admin only, must be used in a group.
    """
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # ✅ Admin check
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    # ✅ Group check
    if chat.type not in ["group", "supergroup"]:
        return await update.message.reply_text("❌ This command must be used in a group.")

    # ✅ Argument check
    if not context.args:
        return await update.message.reply_text("Usage: /banuser <tg_id> [days] (e.g., 3d)")

    try:
        tg_target = int(context.args[0])
    except ValueError:
        return await update.message.reply_text("❌ Please provide a valid numeric Telegram ID.")

    # ✅ Duration (optional)
    duration_days = None
    if len(context.args) > 1:
        duration_str = context.args[1].strip().lower()
        if duration_str.endswith("d") and duration_str[:-1].isdigit():
            duration_days = int(duration_str[:-1])
        else:
            return await update.message.reply_text("⚠️ Duration must be in days, e.g., '3d'.")

    try:
        member = await context.bot.get_chat_member(chat_id, tg_target)
        if member.status in ["administrator", "creator"]:
            return await update.message.reply_text("⚠️ Cannot mute an admin or the group creator.")

        # ✅ Set restriction duration
        until_date = None
        if duration_days:
            until_date = datetime.now(timezone.utc) + timedelta(days=duration_days)

        # ✅ Restrict user (mute fully)
        permissions = ChatPermissions(
            can_send_messages=False,
            can_send_audios=False,
            can_send_documents=False,
            can_send_photos=False,
            can_send_videos=False,
            can_send_video_notes=False,
            can_send_voice_notes=False,
            can_send_polls=False,
            can_invite_users=False,
            can_pin_messages=False,
            can_change_info=False,
            can_add_web_page_previews=False
        )

        await context.bot.restrict_chat_member(
            chat_id=chat_id,
            user_id=tg_target,
            permissions=permissions,
            until_date=until_date
        )

        # ✅ Save temporary bans if timed
        if duration_days:
            async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                await db.execute(
                    "INSERT INTO temp_bans (chat_id, tg_id, unban_time) VALUES (?,?,?)",
                    (chat_id, tg_target, until_date.isoformat())
                )
                await db.commit()

        # ✅ Success messages
        duration_text = f"for {duration_days} days" if duration_days else "permanently"
        await update.message.reply_text(f"✅ User {tg_target} has been muted {duration_text}.")
        await safe_send_dm(
            context,
            tg_target,
            f"🚫 You have been muted in the group '{chat.title}' {duration_text}.",
            group_id=chat_id
        )

    except Forbidden:
        await update.message.reply_text("⚠️ Bot lacks permission to restrict this user.")
    except Exception as e:
        logger.error(f"Failed to restrict user {tg_target}: {e}")
        await update.message.reply_text(f"❌ Failed to mute user: {e}")

async def cmd_kickuser(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Kicks (removes) a specific user from the group permanently until manually unbanned.
    Usage: /kickuser <tg_id>
    Admin only, must be used in a group.
    """

    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # ✅ Admin check
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    # ✅ Group-only restriction
    if chat.type not in ["group", "supergroup"]:
        return await update.message.reply_text("❌ This command must be used in a group.")

    # ✅ Validate argument
    if not context.args:
        return await update.message.reply_text("Usage: /kickuser <tg_id>")

    try:
        tg_target = int(context.args[0])
    except ValueError:
        return await update.message.reply_text("❌ Please provide a valid numeric Telegram ID.")

    try:
        member = await context.bot.get_chat_member(chat_id, tg_target)

        # 🚫 Prevent kicking admins or creators
        if member.status in ["administrator", "creator"]:
            return await update.message.reply_text("⚠️ Cannot kick an admin or the group creator.")

        # ✅ Kick user (ban only — NO unban)
        await context.bot.ban_chat_member(chat_id=chat_id, user_id=tg_target)

        # ✅ DM user politely
        await safe_send_dm(
            context,
            tg_target,
            f"🚫 You have been removed from the group '{chat.title}'.\n\n"
            "If you think this was a mistake, please contact an admin to review your case.",
            group_id=chat_id
        )

        # ✅ Confirmation in group
        await update.message.reply_text(f"✅ User {tg_target} has been removed and banned from the group.")

    except Forbidden as e:
        logger.warning(f"Bot lacks permission to kick user {tg_target}: {e}")
        await update.message.reply_text("⚠️ Bot lacks permission to remove this user.")

    except BadRequest as e:
        if "user not found" in str(e).lower() or "chat not found" in str(e).lower():
            await update.message.reply_text("⚠️ User not found or already left the group.")
        else:
            logger.error(f"BadRequest while kicking user {tg_target}: {e}")
            await update.message.reply_text(f"❌ Failed to kick user: {e}")

    except Exception as e:
        logger.error(f"Unexpected error while kicking user {tg_target}: {e}")
        await update.message.reply_text(f"❌ Unexpected error: {e}")

async def apply_group_ban(context, chat_id: int, tg_ids: list[int], reason: str = None, duration_days: int = None, penalty: int = -10):
    """Shared function for banning users in a group (used by /bandefaulters and /fakedone)."""
    now = datetime.now(timezone.utc)
    unban_iso = None
    if duration_days:
        unban_iso = (now + timedelta(days=duration_days)).isoformat()
    banned = 0
    group_title = await get_group_title(chat_id)
    for tg_id in tg_ids:
        try:
            perms = ChatPermissions(
                can_send_messages=False,
                can_send_media_messages=False,
                can_send_polls=False,
                can_send_other_messages=False,
                can_add_web_page_previews=False,
                can_change_info=False,
                can_invite_users=False,
                can_pin_messages=False,
            )
            until_date = (now + timedelta(days=duration_days)) if duration_days else None
            await context.bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=tg_id,
                permissions=perms,
                until_date=until_date
            )
            async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                await db.execute("INSERT INTO temp_bans (chat_id, tg_id, unban_time) VALUES (?,?,?)", (chat_id, tg_id, unban_iso))
                await db.commit()
            await increment_reputation(tg_id, penalty, context=context, chat_id=chat_id)
            msg_reason = reason or "rule violation"
            await safe_send_dm(context, tg_id, f"🚫 You were banned in group '{group_title}' ({chat_id}) due to {msg_reason}. {'You will be unbanned in ' + str(duration_days) + ' days.' if duration_days else ''}", group_id=chat_id)
            banned += 1
        except Exception as e:
            logger.error(f"Failed to ban {tg_id} in {chat_id}: {e}")
    return banned

async def cmd_fakedone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Marks specific users as 'fake done' and restricts them (mutes) for a period.
    Usage:
      /fakedone [<Nd>] <tg_id>,<tg_id>,...
      e.g. /fakedone 3d 12345,67890
    """
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # ✅ Admin-only check
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")

    if chat.type not in ["group", "supergroup"]:
        return await update.message.reply_text("❌ This command must be used in a group.")

    if not context.args:
        return await update.message.reply_text(
            "Usage: /fakedone [<Nd>] <tg_id>,<tg_id>,...\nExample: /fakedone 3d 12345,67890"
        )

    args = context.args
    duration_days = None
    ids_part = None

    # ✅ Parse optional duration
    if args[0].endswith("d") and args[0][:-1].isdigit():
        duration_days = int(args[0][:-1])
        ids_part = " ".join(args[1:])
    else:
        ids_part = " ".join(args)

    # ✅ Extract TG IDs
    ids = [s.strip() for s in re.split(r"[,\s]+", ids_part) if s.strip().isdigit()]
    if not ids:
        return await update.message.reply_text("❌ No valid Telegram IDs provided.")

    until_date = None
    if duration_days:
        until_date = datetime.now(timezone.utc) + timedelta(days=duration_days)

    permissions = ChatPermissions(
        can_send_messages=False,
        can_send_audios=False,
        can_send_documents=False,
        can_send_photos=False,
        can_send_videos=False,
        can_send_video_notes=False,
        can_send_voice_notes=False,
        can_send_polls=False,
        can_invite_users=False,
        can_pin_messages=False,
        can_change_info=False,
        can_add_web_page_previews=False,
    )

    success_count = 0
    failed_count = 0

    for tg_id_str in ids:
        tg_id = int(tg_id_str)
        try:
            member = await context.bot.get_chat_member(chat_id, tg_id)
            if member.status in ["administrator", "creator"]:
                continue  # ✅ Skip admins

            await context.bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=tg_id,
                permissions=permissions,
                until_date=until_date
            )

            # ✅ Optional: log fake done penalty
            async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                await db.execute(
                    "INSERT INTO temp_bans (chat_id, tg_id, unban_time, reason, penalty) VALUES (?, ?, ?, ?, ?)",
                    (chat_id, tg_id, until_date.isoformat() if until_date else None, "fake done", -10)
                )
                await db.commit()

            success_count += 1

            # ✅ Notify user privately
            duration_text = f"for {duration_days} days" if duration_days else "permanently"
            await safe_send_dm(
                context,
                tg_id,
                f"🚫 You have been muted in *{chat.title}* {duration_text} due to fake participation (‘fake done’).",
                group_id=chat_id,
            )

        except Exception as e:
            logger.error(f"Failed to restrict fake done user {tg_id}: {e}")
            failed_count += 1

    # ✅ Summary
    msg = f"✅ Fake done action complete. Muted {success_count} user(s)"
    if duration_days:
        msg += f" for {duration_days} day(s)"
    msg += "."
    if failed_count > 0:
        msg += f" ⚠️ Failed to restrict {failed_count} user(s)."
    await update.message.reply_text(msg)

# ✅ Start media-only mode
async def cmd_sr(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Restricts group so members can only send photos and videos (no text, polls, links, etc.).
    Usage: /sr
    """
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    # --- Admin & permission checks ---
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if chat.type not in ["group", "supergroup"]:
        return await update.message.reply_text("❌ This command can only be used in groups.")

    try:
        bot_member = await context.bot.get_chat_member(chat_id, context.bot.id)
        if bot_member.status not in ["administrator", "creator"]:
            return await update.message.reply_text("❌ Bot must be an admin to use this command.")
        if not bot_member.can_restrict_members:
            return await update.message.reply_text("❌ Bot must have 'can restrict members' permission to use this command.")
    except Exception as e:
        logger.error(f"Failed to check bot status: {e}")
        return await update.message.reply_text("❌ Unable to verify bot permissions.")

    # --- Apply media-only permissions ---
    try:
        permissions = ChatPermissions(
            can_send_messages=False,      # ❌ No plain text
            can_send_audios=False,
            can_send_documents=False,
            can_send_photos=True,         # ✅ Allow images
            can_send_videos=True,         # ✅ Allow videos
            can_send_video_notes=False,
            can_send_voice_notes=False,
            can_send_polls=False,
            can_invite_users=False,
            can_pin_messages=False,
            can_change_info=False,
            can_add_web_page_previews=False
        )

        await context.bot.set_chat_permissions(chat_id, permissions)

        # --- Save state to DB ---
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            await db.execute(
                "INSERT OR REPLACE INTO group_settings (chat_id, media_only) VALUES (?, 1)",
                (chat_id,)
            )
            await db.commit()

        await update.message.reply_text(
            "✅ *Media-Only Mode Enabled*\n"
            "Members can now only send *photos and videos*.\n"
            "_Text messages and other media are restricted._",
            parse_mode="Markdown"
        )

    except Exception as e:
        logger.error(f"Failed to set permissions for group {chat_id}: {e}")
        await update.message.reply_text(f"❌ Failed to update permissions: {e}")


# ✅ End media-only mode
async def cmd_er(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Restores normal permissions (allows all messages and media).
    Usage: /er
    """
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if chat.type not in ["group", "supergroup"]:
        return await update.message.reply_text("❌ This command can only be used in groups.")

    try:
        bot_member = await context.bot.get_chat_member(chat_id, context.bot.id)
        if bot_member.status not in ["administrator", "creator"]:
            return await update.message.reply_text("❌ Bot must be an admin to use this command.")
        if not bot_member.can_restrict_members:
            return await update.message.reply_text("❌ Bot must have 'can restrict members' permission to use this command.")
    except Exception as e:
        logger.error(f"Failed to check bot status: {e}")
        return await update.message.reply_text("❌ Unable to verify bot permissions.")

    # --- Restore normal permissions ---
    try:
        permissions = ChatPermissions(
            can_send_messages=True,
            can_send_audios=False,
            can_send_documents=True,
            can_send_photos=True,
            can_send_videos=True,
            can_send_video_notes=False,
            can_send_voice_notes=False,
            can_send_polls=False,
            can_invite_users=False,
            can_pin_messages=False,
            can_change_info=False,
            can_add_web_page_previews=True
        )

        await context.bot.set_chat_permissions(chat_id, permissions)

        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            await db.execute(
                "INSERT OR REPLACE INTO group_settings (chat_id, media_only) VALUES (?, 0)",
                (chat_id,)
            )
            await db.commit()

        await update.message.reply_text(
            "✅ *Media-Only Mode Disabled*\n"
            "Members can now send *text, photos, videos,* and other media normally.",
            parse_mode="Markdown"
        )

    except Exception as e:
        logger.error(f"Failed to restore permissions for group {chat_id}: {e}")
        await update.message.reply_text(f"❌ Failed to restore permissions: {e}")

async def cmd_rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    rules_text = """
The Mastermind Rule

We run fair, high-trust X (Twitter) engagement sessions.  
Follow the rules — earn reputation. Break them — lose access.

Reputation System (Global)

| Action | Points |
|-------|--------|
| "done" / "ad" | +10 |
| No signout | -10 |
| Fake "done" | -20 |
| Multiple links | -5 |
| X ID conflict | -5 |
| Warning DM | -30 |
| Global kick or mute | -50 |

> Reset: Every Monday 00:00 African Time (UTC+2)

One Link Per Session
• Only 1 X link allowed  
• Extra → deleted + -5 rep  
• Tracking links → auto deleted

One Telegram = One X ID
• First link → locks X ID
• Change? Use /changexid @new → admin approval

Member Commands (Bot DM)
• /points • /myxid • /mydrops • /changexid @new

Penalties
• -50 rep → Kicked or Muted in all groups  
• Admins can kick defaulters

Check rep: /points  
Need help? Ask Creator Defi Xpert
""".strip()

    if chat.type == 'private':
        # send directly (safe_send_dm handles escaping)
        await safe_send_dm(
            context,
            user.id,
            rules_text,
            parse_mode="MarkdownV2"
        )
        return

    # In group → DM user instead
    success = await safe_send_dm(
        context,
        user.id,
        rules_text,
        group_id=chat.id,
        parse_mode="MarkdownV2"
    )

    if success:
        await update.message.reply_text(
            f"@{user.username or user.first_name}, rules sent in DM!",
            disable_notification=True
        )

# Store manual parts globally (outside function)

# ✅ FULL FIXED MANUAL_PARTS (HTML-SAFE)
MANUAL_PARTS = [
    """
<b>Engagement Bot - Admin Manual</b>

Use this bot to run <b>X (Twitter) engagement sessions</b> in multiple groups.  
Sessions are <b>group-isolated</b> — drops, signouts, and data are per group.  
<b>Reputation & X ID mapping</b> are <i>global</i> across all groups.

<b>Session Flow</b>
1. <b>Start</b>: /startsession [minutes] → Members drop X links  
2. <b>End</b>: /endsession → Auto-starts <i>signout period</i>  
3. <b>Signout</b>: Members say <b>"done"</b> or <b>"ad"</b> → earn <b>+10 rep</b>  
4. <b>Stop</b>: /stopsignout → <b>-10 rep</b> for defaulters  
5. <b>Clear</b>: /clearsession → Delete <b>all</b> session messages + data

<b>Core Admin Commands (Use in Group)</b>
• /approvegroup — Approve a Group for use by super Admin
• /startsession [min] — Start (auto-end in X min)
• /endsession — End + start signout  
• /signout — Start signout for last session auto endsession
• /stopsignout — End signout + penalize  
• /clearsession — Delete <b>all</b> messages/DB  
• /summary — Stats: drops/done/defaulters  
• /getdroplist — List all droppers usernames  
• /defaulters — List defaulters (TG ID)  
• /audit — Signed vs defaulters report  
• /multiplelinks — > multilink droppers  
• /bandefaulters 7d — Temp ban defaulters  
• /kickdefaulters — Permanent kick  
• /export — CSV to your DM  
• /leaderboard — (admin-only) Get the list of the first 10 members with highest points  
• /getgroupid — (admin-only) Copy chat ID
""".strip(),

    """
<b>User Management</b>

<b>Members (Anywhere):</b>
• /points — Your rep score  
• /myxid — Registered X username  
• /mydrops — All drops + status  
• /changexid @new — Request change  
• /rules — Full rules in DM  

<b>Admin Only (DM/Group):</b>
• /approve &lt;tg_id&gt; — OK X change  
• /unapprove &lt;tg_id&gt; — Deny  
• /viewpending — Pending requests  
• /getid @user — TG ID lookup 
• /userpoint &lt;id&gt; — Check Member Rep Point
• /warnuser &lt;id&gt; msg — Warning DM  
• /addpoints &lt;id&gt; 10 — +rep  
• /banuser &lt;id&gt; 3d — Ban (days)  
• /kickuser &lt;id&gt; — Kick  
• /unban &lt;id&gt; — Unban  
• /notify msg — DM all droppers  

<b>Pro Tips:</b>
• Use <b>/adminmenu</b> (DM) for <i>interactive</i> group management  
• Rep resets <b>Monday 00:00 UTC+2</b>
""".strip(),

    """
<b>Group Tools & Reputation</b>

<b>Silent Mode:</b>
• /sr → Media <i>ONLY</i>  
• /er → Full access

<b>Tools:</b>
• /setreminder 15 — Set reminder in minutes  
• /stats — View group stats  
• /resetdata — Clear session data  
• /fakedone 3d id1,id2 — Mark fake done

<b>Reputation (Global)</b>
• <code>+10</code> done/ad  
• <code>-10</code> No signout  
• <code>-20</code> Fake done  
• <code>-5</code> Multi/conflict  
• <code>-30</code> Warning  
• <code>-50</code> GLOBAL MUTE

<i>Monday Reset UTC+2</i>

<b>/adminmenu</b> → Interactive DM Panel!  
<i>Ping Creator Defi Xpert if help is needed</i>
""".strip(),
]
async def cmd_manual(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return
    if update.effective_chat.type != 'private':
        return await update.message.reply_text("This command is only available in private messages (DM).")

    # Default to part 1
    try:
        part = int(context.args[0]) if context.args else 1
    except:
        part = 1
    part = max(1, min(part, len(MANUAL_PARTS)))

    content = MANUAL_PARTS[part - 1]

    # Build navigation
    keyboard = []
    nav = []
    if part > 1:
        nav.append(InlineKeyboardButton("Previous", callback_data=f"manual_{part-1}"))
    if part < len(MANUAL_PARTS):
        nav.append(InlineKeyboardButton("Next", callback_data=f"manual_{part+1}"))
    if nav:
        keyboard.append(nav)
    keyboard.append([InlineKeyboardButton("Close", callback_data="manual_close")])

    text = f"<b>Manual — Part {part}/{len(MANUAL_PARTS)}</b>\n\n{content}"

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(keyboard),
        disable_web_page_preview=True
    )
async def manual_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "manual_close":
        await query.edit_message_text("Manual closed.")
        return

    if query.data.startswith("manual_"):
        try:
            part = int(query.data.split("_")[1])
        except:
            return

        part = max(1, min(part, len(MANUAL_PARTS)))
        content = MANUAL_PARTS[part - 1]

        keyboard = []
        nav = []
        if part > 1:
            nav.append(InlineKeyboardButton("Previous", callback_data=f"manual_{part-1}"))
        if part < len(MANUAL_PARTS):
            nav.append(InlineKeyboardButton("Next", callback_data=f"manual_{part+1}"))
        if nav:
            keyboard.append(nav)
        keyboard.append([InlineKeyboardButton("Close", callback_data="manual_close")])

        text = f"<b>Manual — Part {part}/{len(MANUAL_PARTS)}</b>\n\n{content}"

        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(keyboard),
            disable_web_page_preview=True
        )

# ----------------------------
# Message handlers (drops and done detection)
# ----------------------------

async def handle_session_drop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Routes a topic message into your existing full session logic.
    This avoids duplicating the entire old session rules.
    """
    # We simply reuse your existing session handler.
    return await handle_old_session_logic(update, context)


# ================================================================
#  SIGNOUT-MODE TOPIC HANDLER
#  Only handles "done" messages inside signout topic.
# ================================================================
async def handle_signout_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handles 'done' messages inside a signout topic.
    Behaves exactly like your existing signout logic.
    """
    message = update.message
    if not message or not message.text:
        return

    chat = update.effective_chat
    chat_id = chat.id
    user = update.effective_user
    text = message.text.strip()

    # Signout must be active
    signout_id = await get_signout_active_session_id(chat_id)
    if not signout_id:
        return  # Ignore messages when signout is off

    # Accept only "done"
    if not re.search(r"\bdone\b", text, re.IGNORECASE):
        try:
            await message.delete()
        except:
            pass
        return

    # User must have dropped earlier
    has_drop = await user_has_drop_in_session(signout_id, chat_id, user.id)
    if not has_drop:
        return await message.reply_text("⚠ You didn't drop in this session.")

    # Add done record
    await add_done(
        signout_id, chat_id,
        user.id, user.username or ""
    )

    # +10 reputation
    await increment_reputation(
        user.id, 10, context=context, chat_id=chat_id
    )

    # Get X username for display
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute(
            "SELECT x_username FROM xid_map WHERE tg_id=?",
            (user.id,)
        )
        row = await cur.fetchone()

    xid = f"@{row[0].lstrip('@')}" if row and row[0] else "@unknown"

    # Notify group
    await message.reply_text(
        f"✅ The user with the X ID {xid} has signed out!"
    )

    return

async def handle_old_session_logic(update, context):
    """
    Your original session logic WITHOUT topic routing.
    Used only when message is NOT inside a topic.
    """
    message = update.message
    if not message:
        return

    chat = update.effective_chat
    chat_id = chat.id
    if chat.type not in ['group', 'supergroup']:
        return

    text = message.text or message.caption or ""
    tg_id = message.from_user.id
    tg_username = message.from_user.username or ""

    # --- 1️⃣ Media-only enforcement ---
    try:
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur = await db.execute("SELECT media_only FROM group_settings WHERE chat_id=?", (chat_id,))
            row = await cur.fetchone()
            media_only = row[0] if row and row[0] else 0
        if media_only and not any([message.photo, message.video, message.document, message.audio, message.voice, message.sticker]) and not message.caption:
            await message.delete()
            return
    except Exception as e:
        logger.error(f"Media-only check failed for chat {chat_id}: {e}")

    # --- 2️⃣ Record messages for clearing ---
    if not text.startswith('/'):
        try:
            active_session_for_record = await get_active_session_id(chat_id) or await get_signout_active_session_id(chat_id)
            if active_session_for_record and hasattr(message, 'message_id'):
                await record_session_message(active_session_for_record, chat_id, message.message_id)
        except Exception as e:
            logger.error(f"Failed to record session message: {e}")

    # --- 3️⃣ Handle 'done' message during signout ---
    if re.search(r"\bdone\b", text, re.IGNORECASE) or text.strip().lower() == 'ad':
        signout_id = await get_signout_active_session_id(chat_id)
        if not signout_id:
            return

        has_drop = await user_has_drop_in_session(signout_id, chat_id, tg_id)
        if not has_drop:
            await message.reply_text("You didn't drop a link in this session.")
            return

        await add_done(signout_id, chat_id, tg_id, tg_username)
        await increment_reputation(tg_id, 10, context=context, chat_id=chat_id)

        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur = await db.execute("SELECT x_username FROM xid_map WHERE tg_id=?", (tg_id,))
            row = await cur.fetchone()
            xid = f"@{row[0].lstrip('@')}" if row and row[0] else "@unknown"

        await message.reply_text(f"✅ The user with the xid {xid} has signed out!")
        return

    # --- 4️⃣ Delete links with tracking parameters ---
    if '?' in text and ('x.com' in text or 'twitter.com' in text):
        try:
            await message.delete()
        except:
            pass
        await safe_send_dm(context, tg_id, f"❌ Your link in '{chat.title}' was deleted because tracking parameters were detected. Please share a clean link.")
        return

    # --- 5️⃣ Handle X/Twitter drops ---
    extracted = extract_x_from_link(text)
    if extracted:
        x_username, status_id = extracted
        if is_admin(tg_id):
            return

        # --- Auto-register X ID ---
        try:
            async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                cur = await db.execute("SELECT x_username FROM xid_map WHERE tg_id=?", (tg_id,))
                row = await cur.fetchone()
                if not row:
                    await db.execute(
                        "INSERT INTO xid_map (tg_id, tg_username, x_username) VALUES (?, ?, ?)",
                        (tg_id, tg_username, x_username)
                    )
                    await db.commit()
        except Exception:
            pass

        # --- Session validation ---
        active_id = await get_active_session_id(chat_id)
        signout_id = await get_signout_active_session_id(chat_id)
        if signout_id or not active_id:
            await message.delete()
            msg = "⚠ You can’t drop a link while signout is active." if signout_id else "⚠ No active session right now."
            await safe_send_dm(context, tg_id, msg, group_id=chat_id)
            return

        session_id = active_id

        # --- Validate X ID ---
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur = await db.execute("SELECT x_username FROM xid_map WHERE tg_id=?", (tg_id,))
            row = await cur.fetchone()
            if row and row[0]:
                registered_x = row[0].lower().lstrip('@')
                if registered_x != x_username.lower().lstrip('@'):
                    await safe_send_dm(context, tg_id, "Your X ID differs from registered X ID. Use /changexid to update it.", group_id=chat_id)
                    await message.delete()
                    return

        # --- Check multiple drops ---
        existing_count = await get_drop_count(session_id, chat_id, tg_id)
        if existing_count > 0:
            await safe_send_dm(context, tg_id, f"❌ Multiple drops are not allowed in '{chat.title}'. You were penalized -5 reputation.", group_id=chat_id)
            await increment_reputation(tg_id, -5, context=context, chat_id=chat_id, reason="multiple drops")
            await message.delete()
            return

        # --- Duplicate drop ---
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur = await db.execute("SELECT COUNT(*) FROM drops WHERE session_id=? AND chat_id=? AND link LIKE ?", (session_id, chat_id, f"%{status_id}%"))
            row = await cur.fetchone()
            if row and row[0] > 0:
                await safe_send_dm(context, tg_id, "❌ Duplicate drop detected.", group_id=chat_id)
                await increment_reputation(tg_id, -5, context=context, chat_id=chat_id, reason="duplicate drop")
                await message.delete()
                return

        # --- Ownership conflict ---
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur_conf = await db.execute("SELECT tg_id FROM xid_map WHERE x_username=? AND tg_id != ?", (x_username, tg_id))
            row_conf = await cur_conf.fetchone()
            if row_conf:
                await safe_send_dm(context, tg_id, f"❌ The link for {x_username} is already associated with another account.", group_id=chat_id)
                await increment_reputation(tg_id, -5, context=context, chat_id=chat_id, reason="ownership conflict")
                await message.delete()
                return

        # --- Record drop ---
        try:
            await add_drop(session_id, chat_id, tg_id, tg_username, x_username, text, getattr(message, 'message_id', None))
        except Exception:
            await safe_send_dm(context, tg_id, "❌ Failed to register your drop.", group_id=chat_id)
            await message.delete()
        return

    # --- 6️⃣ Delete pure text messages if media-only enabled ---
    try:
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur = await db.execute("SELECT media_only FROM group_settings WHERE chat_id=?", (chat_id,))
            row = await cur.fetchone()
            media_only = row[0] if row and row[0] else 0
        if media_only and not any([message.photo, message.video, message.document, message.audio, message.voice, message.sticker]) and not message.caption:
            await message.delete()
    except Exception:
        pass
   


async def handle_new_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    if not message:
        return

    chat = update.effective_chat
    chat_id = chat.id
    tg_id = message.from_user.id
    text = message.text or message.caption or ""

    # THREAD / TOPIC detection
    thread_id = getattr(message, "message_thread_id", None)

    # If message is inside a topic → use new logic
    if thread_id:
        # Register if missing
        await register_topic_if_missing(chat_id, thread_id, topic_name="")

        topic = await get_topic(chat_id, thread_id)
        if topic and topic["approved"]:

            mode = (topic["mode"] or "session").lower()

            # Signout topic
            if mode.startswith("signout"):
                return await handle_signout_message(update, context)

            # Links:N
            if "links" in mode or re.search(r"\d+", mode):
                n = int(re.search(r"\d+", mode).group(1))
                return await handle_links_drop(update, context, topic, n)

            # Session mode inside topic
            return await handle_session_drop(update, context)

        # Topic not approved → reject drops
        try:
            await message.delete()
        except:
            pass
        await safe_send_dm(context, tg_id, "This topic is NOT approved for drops.", group_id=chat_id)
        return

    # -------- Fallback: not inside topic --------
    # Use your old classic logic
    return await handle_old_session_logic(update, context)

# ----------------------------
# Chat member updates (register group when bot added)
# ----------------------------

async def my_chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Register group when bot is added or promoted, and notify admins for approval."""
    chat = update.effective_chat
    if not chat:
        return
    chat_id = chat.id

    # Only respond in groups
    if chat.type not in ['group', 'supergroup']:
        return

    try:
        cm: ChatMemberUpdated = update.my_chat_member
        new_status = cm.new_chat_member.status
        old_status = cm.old_chat_member.status
        from_user = update.effective_user

        # If bot is added or promoted to admin
        if new_status in ["member", "administrator"] and old_status in ["left", "kicked", "restricted"]:
            await ensure_group_registered(chat.id, chat.title)

            # Notify main admins about new group
            for admin_id in ADMIN_IDS:
                try:
                    await context.bot.send_message(
                        chat_id=admin_id,
                        text=(
                            f"⚠️ *New group detected!*\n"
                            f"• Title: *{chat.title}*\n"
                            f"• ID: `{chat.id}`\n"
                            f"• Added by: @{from_user.username or from_user.id}\n\n"
                            f"Use `/approvegroup {chat.id}` to approve this group."
                        ),
                        parse_mode="Markdown"
                    )
                except Exception as e:
                    logger.error(f"Failed to notify admin {admin_id}: {e}")

            # Let the group know it’s pending approval
            await context.bot.send_message(
                chat_id=chat.id,
                text=(
                    "👋 Hello! This group has been registered.\n\n"
                    "🚫 You can't start a session until an admin approves it."
                )
            )

    except Exception as e:
        logger.error(f"Error in my_chat_member_update: {e}")
        # fallback: always try to register
        try:
            from_user = update.effective_user
            await ensure_group_registered(chat.id, chat.title)
        except Exception as ex:
            logger.error(f"Fallback ensure_group_registered failed: {ex}")

# ----------------------------
# Startup
# ----------------------------
async def on_startup(app):
    await init_db()
    await migrate_db()  # Run migration on startup
    # start weekly reset task
    asyncio.create_task(weekly_reputation_reset())
    asyncio.create_task(unban_expired())
    logger.info("Bot started and DB initialized.")
async def cmd_getgroupid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    await update.message.reply_text(f"Group: {chat.title}\nID: {chat.id}")

async def cmd_approvegroup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin approves the current group to use the bot."""
    user = update.effective_user
    chat = update.effective_chat
    chat_id = chat.id

    if not is_admin(user.id):
        return await update.message.reply_text("❌ Only admins can approve groups.")

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        await db.execute("""
            INSERT OR REPLACE INTO allowed_groups (chat_id, title, approved)
            VALUES (?, ?, 1)
        """, (chat_id, chat.title))
        await db.commit()

    await update.message.reply_text(
        f"✅ Group '{chat.title}' (ID: {chat_id}) has been approved successfully!"
    )

async def cmd_getid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
        
    if not context.args:
        return await update.message.reply_text("Usage: /getid <username or @username>")
    
    query = context.args[0].lstrip('@').lower()
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute(
            "SELECT tg_id, tg_username FROM xid_map WHERE LOWER(tg_username)=?", (query,)
        )
        row = await cur.fetchone()
    
    if row:
        tg_id, tg_username = row
        text = (
            f"👤 <b>User:</b> @{tg_username}\n"
            f"🆔 <b>TG ID:</b> <code>{tg_id}</code>"
        )
        return await update.message.reply_text(text, parse_mode="HTML")
    
    await update.message.reply_text("User not found in database.")

# ---------------------------
# ADMIN INLINE MENU (DM-only) - FULL IMPLEMENTATION
# ---------- /adminmenu (DM only, admin only) ----------
async def cmd_adminmenu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return await update.message.reply_text("❌ Admin only.")
    if update.effective_chat.type != "private":
        return await update.message.reply_text("⛔ Use this command in DM only.")
    # load groups
    # --- ONLY REAL GROUPS (supergroup or group) ---
    valid_groups = []
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT chat_id, title FROM groups ORDER BY title ASC")
        rows = await cur.fetchall()

    for cid, title in rows:
        try:
            chat = await context.bot.get_chat(cid)
            if chat.type in ["group", "supergroup"]:
                valid_groups.append((cid, title or chat.title or "Unnamed Group"))
        except Exception as e:
            logger.warning(f"Skipping invalid chat_id {cid}: {e}")

    if not valid_groups:
        return await update.message.reply_text("No valid groups registered yet.")

    groups = valid_groups
    # --- END OF FIX ---
    if not groups:
        return await update.message.reply_text("⚠ No groups registered yet.")
    keyboard = []
    for cid, title in groups:
        label = title if title else str(cid)
        keyboard.append([InlineKeyboardButton(label, callback_data=f"group_select:{cid}")])
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("🧩 Select a group to manage:", reply_markup=reply_markup)


# ---------- Helper functions for admin menu ----------
def build_group_admin_keyboard():
    """Build the inline keyboard for group admin menu."""
    kb = [
        [InlineKeyboardButton("📊 Summary", callback_data="action:summary"),
         InlineKeyboardButton("🧾 Audit", callback_data="action:audit")],
        [InlineKeyboardButton("📜 Droplist", callback_data="action:droplist"),
         InlineKeyboardButton("❌ Defaulters", callback_data="action:defaulters")],
        [InlineKeyboardButton("🚫 Ban Defaulters", callback_data="action:bandefaulters"),
         InlineKeyboardButton("🕵 Auto Check Defaulters", callback_data="action:autocheck")],
        [InlineKeyboardButton("⏳ View Pending", callback_data="action:viewpending"),
         InlineKeyboardButton("🔁 Reset Data", callback_data="action:resetdata")],
        [InlineKeyboardButton("📈 Statistics", callback_data="action:stats")],
        [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
         InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
    ]
    return InlineKeyboardMarkup(kb)

def build_nav_keyboard():
    """Build the inline keyboard for navigation (back/exit)."""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
         InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
    ])

async def get_group_title(chat_id: int) -> str:
    """Fetch the title of a group by chat_id."""
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT title FROM groups WHERE chat_id=?", (chat_id,))
        row = await cur.fetchone()
        return row[0] if row and row[0] else str(chat_id)

async def show_group_admin_menu(context, chat_id: int, query_or_update):
    """Display the admin menu for a specific group."""
    group_title = await get_group_title(chat_id)
    reply_markup = build_group_admin_keyboard()
    text = f"⚙ Admin Panel for Group: {group_title} (ID: {chat_id})\nSelect an action:"
    if query_or_update and hasattr(query_or_update, "edit_message_text"):
        await query_or_update.edit_message_text(text, reply_markup=reply_markup)
        context.user_data["menu_message_id"] = query_or_update.message.message_id
    elif query_or_update and hasattr(query_or_update, "message"):
        msg = await query_or_update.message.reply_text(text, reply_markup=reply_markup)
        context.user_data["menu_message_id"] = msg.message_id


# ---------- core helpers: a robust fake update for commands ----------
def _make_fake_chat(chat_id):
    class FakeChat:
        def __init__(self, chat_id):
            self.id = chat_id
            self.type = "supergroup"
            self.title = f"Group {chat_id}"
    return FakeChat(chat_id)

def _make_fake_message_for_capture(buffer: StringIO):
    class FakeMessage:
        async def reply_text(self, text=None, *args, **kwargs):
            if text is None:
                text = ""
            buffer.write(str(text) + "\n")
            return None
        async def reply_markdown(self, text=None, *args, **kwargs):
            if text is None:
                text = ""
            buffer.write(str(text) + "\n")
            return None
        async def reply_html(self, text=None, *args, **kwargs):
            if text is None:
                text = ""
            buffer.write(str(text) + "\n")
            return None
    return FakeMessage()

def _make_fake_message_no_capture():
    class FakeMessage:
        async def reply_text(self, *a, **kw):
            return None
        async def reply_markdown(self, *a, **kw):
            return None
        async def reply_html(self, *a, **kw):
            return None
    return FakeMessage()


async def capture_command_output(command_func, update, context, chat_id):
    """
    Run a group-only command function (async) with a fake update so its reply_text calls
    are captured and returned as a single string. The command still sees a valid
    effective_chat (id/type/title) and effective_user, so it should behave normally.
    """
    buffer = StringIO()
    class FakeUpdate:
        def __init__(self, chat_id, user):
            self.message = _make_fake_message_for_capture(buffer)
            self.effective_chat = _make_fake_chat(chat_id)
            self.effective_user = user
            self.callback_query = None
            # keep attributes some commands may use:
            self.effective_message = self.message
    fake_update = FakeUpdate(chat_id, update.effective_user)
    try:
        await command_func(fake_update, context)
    except Exception as e:
        # capture exception text so admin sees it
        buffer.write(f"⚠ Command error: {e}\n")
    return buffer.getvalue().strip()


async def fake_update_for_action(update, chat_id):
    """
    Return a minimal fake update to run commands that should act on the group but don't
    need their text captured. This provides .effective_chat, .message, .effective_user.
    """
    class FakeUpdate:
        def __init__(self, chat_id, user):
            self.effective_chat = _make_fake_chat(chat_id)
            self.message = _make_fake_message_no_capture()
            self.effective_user = user
            self.callback_query = None
            self.effective_message = self.message
    return FakeUpdate(chat_id, update.effective_user)


# ---------- callback handler for admin menu ----------
async def handle_admin_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try:
        await query.answer()
    except Exception:
        # Query is too old or invalid, ignore
        return
    data = query.data or ""
    # group select
    if data.startswith("group_select:"):
        chat_id = int(data.split(":", 1)[1])
        context.user_data["target_group"] = chat_id
        return await show_group_admin_menu(context, chat_id, query)
    # nav
    if data == "nav:back":
        if "target_group" in context.user_data:
            chat_id = context.user_data["target_group"]
            return await show_group_admin_menu(context, chat_id, query)
        else:
            context.user_data.pop("target_group", None)
            # load groups
            async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                cur = await db.execute("SELECT chat_id, title FROM groups ORDER BY title ASC")
                groups = await cur.fetchall()
            if not groups:
                return await query.edit_message_text("⚠ No groups registered yet.")
            keyboard = []
            for cid, title in groups:
                label = title if title else str(cid)
                keyboard.append([InlineKeyboardButton(label, callback_data=f"group_select:{cid}")])
            reply_markup = InlineKeyboardMarkup(keyboard)
            return await query.edit_message_text("🧩 Select a group to manage:", reply_markup=reply_markup)
    if data == "nav:exit":
        context.user_data.pop("target_group", None)
        return await query.edit_message_text("✅ Exited admin menu. You can now type normally.")
    # ensure selected
    if "target_group" not in context.user_data:
        return await query.edit_message_text("⚠ No group selected. Use /adminmenu.")
    chat_id = context.user_data["target_group"]
    # action parse
    action = data.split(":", 1)[1] if ":" in data else data

    # handle confirm_reset
    if data.startswith("confirm_reset:"):
        parts = data.split(":")
        if len(parts) == 3:
            confirm, yes_no, cid = parts
            if confirm == "confirm_reset" and yes_no == "yes":
                # perform reset
                try:
                    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                        await db.execute("DELETE FROM drops WHERE chat_id=?", (int(cid),))
                        await db.execute("DELETE FROM done WHERE chat_id=?", (int(cid),))
                        await db.execute("DELETE FROM sessions WHERE chat_id=?", (int(cid),))
                        await db.execute("DELETE FROM session_messages WHERE chat_id=?", (int(cid),))
                        await db.commit()
                except Exception as e:
                    logger.error(f"Error resetting data in DB for group {cid}: {e}")
                    reply_markup = build_nav_keyboard()
                    return await query.edit_message_text(f"⚠ Error resetting data: {e}", reply_markup=reply_markup)
                # Send group message about reset (best-effort)
                try:
                    await context.bot.send_message(chat_id=int(cid), text="📢 Session data has been reset by an admin.")
                except Exception as e:
                    logger.error(f"Failed to send reset message to group {cid}: {e}")
                reply_markup = build_nav_keyboard()
                return await query.edit_message_text(f"✅ Session data reset for group {cid}.", reply_markup=reply_markup)
            elif yes_no == "no":
                reply_markup = build_nav_keyboard()
                return await query.edit_message_text("Reset cancelled.", reply_markup=reply_markup)
        return await query.edit_message_text("⚠ Invalid reset confirmation.")

    # map actions -> functions below
    if action == "summary":
        return await show_summary_inline(update, context, chat_id)
    if action == "audit":
        return await show_audit_inline(update, context, chat_id)
    if action == "droplist":
        return await show_droplist_inline(update, context, chat_id)
    if action == "defaulters":
        return await show_defaulters_inline(update, context, chat_id)
    if action == "bandefaulters":
        # Check for concluded session and ended signout
        last_session_id = await get_last_concluded_session_id(chat_id)
        if not last_session_id:
            reply_markup = build_nav_keyboard()
            return await query.edit_message_text("⚠️ No concluded session in this group.", reply_markup=reply_markup)
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur = await db.execute("SELECT signout_active FROM sessions WHERE id=? AND chat_id=?", (last_session_id, chat_id))
            row = await cur.fetchone()
            if row and row[0] == 1:
                reply_markup = build_nav_keyboard()
                return await query.edit_message_text("⚠️ Signout period is still active for this session. End it first with /stopsignout.", reply_markup=reply_markup)
        context.user_data["awaiting_ban_days"] = True
        return await query.edit_message_text("⏳ Enter number of days to ban defaulters (e.g. 3 for 3 days).")
    if action == "autocheck":
        # Check for concluded session and ended signout
        last_session_id = await get_last_concluded_session_id(chat_id)
        if not last_session_id:
            reply_markup = build_nav_keyboard()
            return await query.edit_message_text("⚠️ No concluded session in this group.", reply_markup=reply_markup)
        async with aiosqlite.connect(DB_FILE, timeout=30) as db:
            cur = await db.execute("SELECT signout_active FROM sessions WHERE id=? AND chat_id=?", (last_session_id, chat_id))
            row = await cur.fetchone()
            if row and row[0] == 1:
                reply_markup = build_nav_keyboard()
                return await query.edit_message_text("⚠️ Signout period is still active for this session. End it first with /stopsignout.", reply_markup=reply_markup)
        context.user_data["awaiting_autocheck"] = True
        return await query.edit_message_text("📋 Paste the X comment section text (copied from browser):")
    if action == "viewpending":
        return await show_viewpending_inline(update, context, chat_id)
    if action == "resetdata":
        return await show_resetdata_inline(update, context, chat_id)
    if action == "stats":
        return await show_stats_inline(update, context, chat_id)
    return await query.edit_message_text("⚠ Unknown action.")


# ---------- text input handler for ban days and autocheck ----------

async def handle_admin_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return
    if update.effective_chat.type != "private":
        return

    text = (update.message.text or "").strip()
    chat_id = context.user_data.get("target_group")

    # --- Ban Days Flow ---
    if context.user_data.get("awaiting_ban_days"):
        context.user_data.pop("awaiting_ban_days", None)

        if not chat_id:
            return await safe_send_dm(context, user.id, "⚠ No group selected.")

        if not text or not re.match(r"^\d+$", text):
            return await safe_send_dm(context, user.id, "Please enter a valid number of days (e.g. 3).")

        days = int(text)

        # Fetch defaulters from the last concluded session
        last_session_id = await get_last_concluded_session_id(chat_id)
        if not last_session_id:
            return await update.message.reply_text("⚠️ No concluded session to identify defaulters.")

        droppers = await get_all_droppers(last_session_id, chat_id)
        done = await get_done_users(last_session_id, chat_id)

        done_ids = {row[0] for row in done}
        droppers_ids = {row[0] for row in droppers}
        defaulters = droppers_ids - done_ids

        if not defaulters:
            return await update.message.reply_text("No defaulters in the last concluded session.")

        # Calculate restriction expiry
        until_date = int((datetime.now(timezone.utc) + timedelta(days=days)).timestamp())
        restricted_count = 0
        failed_count = 0

        for tg_id in defaulters:
            try:
                member = await context.bot.get_chat_member(chat_id, tg_id)
                if member.status in ("administrator", "creator") or tg_id == context.bot.id:
                    logger.info(f"Skipping admin or bot itself: {tg_id}")
                    continue

                permissions = ChatPermissions(
                    can_send_messages=False,
                    can_send_audios=False,
                    can_send_documents=False,
                    can_send_photos=False,
                    can_send_videos=False,
                    can_send_polls=False,
                    can_send_video_notes=False,
                    can_send_voice_notes=False,
                    can_add_web_page_previews=False,
                    can_change_info=False,
                    can_invite_users=False,
                    can_pin_messages=False,
                )

                await context.bot.restrict_chat_member(
                    chat_id=chat_id,
                    user_id=tg_id,
                    permissions=permissions,
                    until_date=until_date,
                )

                restricted_count += 1
                await safe_send_dm(
                        context,
                        tg_id,
                        f"🚫 You have been restricted in the group for {days} day{'s' if days != 1 else ''} for being a defaulter.",
                        group_id=chat_id,
                    )

            except BadRequest as e:
                if "not found" in str(e).lower() or "user not in group" in str(e).lower():
                    logger.warning(f"Cannot restrict {tg_id} in {chat_id}: user not in group.")
            except Exception as e:
                logger.error(f"Unexpected error restricting {tg_id} in {chat_id}: {e}")
                failed_count += 1

        msg = f"✅ Restricted {restricted_count} defaulter{'s' if restricted_count != 1 else ''} for {days} day{'s' if days != 1 else ''}."
        if failed_count > 0:
            msg += f" Failed to restrict {failed_count} (possibly not in group or bot lacks permissions)."

        # Works for both manual input and admin menu
        if update.message:
            await update.message.reply_text(msg)
        elif update.callback_query:
            await update.callback_query.answer()
            await update.callback_query.message.reply_text(msg)

        return

    # autocheck flow
    if context.user_data.get("awaiting_autocheck"):
        context.user_data.pop("awaiting_autocheck", None)
        if not chat_id:
            return await safe_send_dm(context, update.effective_user.id, "⚠ No group selected.")
        if not text:
            return await safe_send_dm(context, update.effective_user.id, "Please provide the pasted text.")
        try:
            await auto_check_defaulters(context, chat_id, text, update)
        except Exception as e:
            await safe_send_dm(context, update.effective_user.id, f"⚠ Error executing auto check defaulters: {e}")
        return
# --------------------------------------

# --- AUTO CHECK DEFAULTERS (FINAL VERIFIED) ---
async def auto_check_defaulters(context, chat_id: int, pasted_text: str, update: Update):
    """Detect fake done users, remove them from done list, add to defaulters, and penalize them."""
    pasted_usernames = set(u.lower().lstrip('@') for u in re.findall(r'\b@?([a-zA-Z0-9_]{1,15})\b', pasted_text))
    if not pasted_usernames:
        return await update.message.reply_text("⚠ No usernames found in pasted text.")

    last_session_id = await get_last_concluded_session_id(chat_id)
    if not last_session_id:
        return await update.message.reply_text("⚠ No concluded session found for this group.")

    # Check if signout period has ended
    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        cur = await db.execute("SELECT signout_active FROM sessions WHERE id=? AND chat_id=?", (last_session_id, chat_id))
        row = await cur.fetchone()
        if row and row[0] == 1:
            return await update.message.reply_text("⚠ Signout period is still active for this session. End it first with /stopsignout.")

    done_users = await get_done_users(last_session_id, chat_id)
    fake_done = []

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        for tg_id, tg_username in done_users:
            cur = await db.execute("SELECT x_username FROM xid_map WHERE tg_id=?", (tg_id,))
            row = await cur.fetchone()
            if not row or not row[0]:
                continue
            x_user = row[0].lower().lstrip('@')
            if x_user not in pasted_usernames:
                fake_done.append((tg_id, tg_username, row[0]))  # row[0] is @x_username

    if not fake_done:
        return await update.message.reply_text("✅ No fake done users found. All good!")

    bot = context.bot
    penalized_users = []
    group_title = await get_group_title(chat_id)

    async with aiosqlite.connect(DB_FILE, timeout=30) as db:
        for tg_id, tg_username, x_user in fake_done:
            try:
                # Deduct reputation points
                await increment_reputation(tg_id, -20, context=context, chat_id=chat_id)

                # Remove from done
                await db.execute(
                    "DELETE FROM done WHERE session_id=? AND chat_id=? AND tg_id=?",
                    (last_session_id, chat_id, tg_id)
                )

                # Add to defaulter_bans
                until_date = datetime.now(timezone.utc) + timedelta(days=7)
                reason = "Fake done / incomplete engagement"
                await db.execute(
                    """
                    INSERT OR REPLACE INTO defaulter_bans (chat_id, user_id, until_date, restricted, reason)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (chat_id, tg_id, until_date.isoformat(), False, reason)
                )

                await db.commit()
                penalized_users.append((tg_username, x_user))

                # Notify user
                await safe_send_dm(
                    context,
                    tg_id,
                    (
                        f"⚠️ You were flagged for *Fake Done* in group '{group_title}'.\n"
                        f"You lost *20 reputation points* and were added to the defaulters list.\n"
                        f"Reason: {reason}"
                    ),
                    group_id=chat_id,
                    parse_mode="Markdown"
                )

            except Exception as e:
                logger.error(f"❌ Error penalizing fake done user {tg_id}: {e}")

    # --- Send Summary to Group ---
    if penalized_users:
        summary_lines = ["❌ *Fake Done Users Detected & Penalized (-20 points):*"]
        summary_lines += [f"- @{u} ({x})" for u, x in penalized_users]
        summary_lines.append("\n✅ All penalized users were removed from the done list and added to defaulters.")

        summary_msg = "\n".join(summary_lines)

        try:
            # Try replying normally first
            await update.message.reply_text(summary_msg, parse_mode="Markdown")
        except Exception:
            # If update.message is None or fails (e.g. via job), send directly to chat
            await bot.send_message(chat_id, summary_msg, parse_mode="Markdown")

        logger.info(f"✅ Summary sent to group {chat_id}")
    else:
        await update.message.reply_text("✅ No users were penalized (already processed or not found).")

# ---------- implementations for each admin action ----------
# using capture_command_output to show text in DM, but keep group logic intact

async def show_summary_inline(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    try:
        fake_update = await fake_update_for_action(update, chat_id)  # ✅ await added
        out = await capture_command_output(cmd_summary, fake_update, context, chat_id)
        out = out or f"📊 No summary available for group {chat_id}."

        # send captured text in DM (edit the inline message) with back/exit
        reply_markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
                InlineKeyboardButton("❌ Exit", callback_data="nav:exit")
            ]
        ])
        await update.callback_query.edit_message_text(out[:4000], reply_markup=reply_markup)

    except Exception as e:
        reply_markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
                InlineKeyboardButton("❌ Exit", callback_data="nav:exit")
            ]
        ])
        await update.callback_query.edit_message_text(
            f"⚠ Error showing summary: {e}",
            reply_markup=reply_markup
        )

async def show_audit_inline(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    try:
        out = await capture_command_output(cmd_audit, update, context, chat_id)
        out = out or f"🧾 No audit data for group {chat_id}."
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(out[:4000], reply_markup=reply_markup)
    except Exception as e:
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(f"⚠ Error showing audit: {e}", reply_markup=reply_markup)

async def show_droplist_inline(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    try:
        out = await capture_command_output(cmd_getdroplist, update, context, chat_id)
        out = out or f"📜 No droplist for group {chat_id}."
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(out[:4000], reply_markup=reply_markup)
    except Exception as e:
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(f"⚠ Error showing droplist: {e}", reply_markup=reply_markup)

async def show_defaulters_inline(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    try:
        out = await capture_command_output(cmd_defaulters, update, context, chat_id)
        out = out or f"❌ No defaulters for group {chat_id}."
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(out[:4000], reply_markup=reply_markup)
    except Exception as e:
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(f"⚠ Error fetching defaulters: {e}", reply_markup=reply_markup)

async def show_viewpending_inline(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    try:
        out = await capture_command_output(cmd_viewpending, update, context, chat_id)
        out = out or f"⏳ No pending users for group {chat_id}."
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(out[:4000], reply_markup=reply_markup)
    except Exception as e:
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(f"⚠ Error showing pending users: {e}", reply_markup=reply_markup)

async def show_stats_inline(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    try:
        out = await capture_command_output(cmd_stats, update, context, chat_id)
        out = out or f"📈 No stats for group {chat_id}."
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(out[:4000], reply_markup=reply_markup)
    except Exception as e:
        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
             InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
        ])
        await update.callback_query.edit_message_text(f"⚠ Error showing stats: {e}", reply_markup=reply_markup)

async def show_resetdata_inline(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    reply_markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("Yes, Reset", callback_data=f"confirm_reset:yes:{chat_id}"),
         InlineKeyboardButton("No", callback_data=f"confirm_reset:no:{chat_id}")],
        [InlineKeyboardButton("⬅ Back", callback_data="nav:back"),
         InlineKeyboardButton("❌ Exit", callback_data="nav:exit")]
    ])
    await update.callback_query.edit_message_text(f"Are you sure you want to reset data for group {chat_id}? This will delete all session data.", reply_markup=reply_markup)


# ---------- Auto-check function note ----------
# This relies on your auto_check_defaulters(context, chat_id, pasted_text, update)
# which you said you already had. It will run and reply in DM (we pass the real DM update).
# If your auto_check_defaulters expects different args adjust accordingly.


def build_app():
    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .http_version("1.1")
        .connection_pool_size(512)
        .rate_limiter(AIORateLimiter())
        .build()
    )

    #Command handlers
    # Register message handler for drops (must be after Application build)  
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, handle_admin_text_input))  
    app.add_handler(CallbackQueryHandler(manual_button, pattern="^manual_"))
    app.add_handler(CallbackQueryHandler(manual_button, pattern="^manual_close$"))

    app.add_handler(CallbackQueryHandler(handle_nreaction_callback, pattern=r"^nreact:"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, admin_confirm_links_mode))


    app.add_handler(CommandHandler("adminmenu", cmd_adminmenu))
    app.add_handler(CallbackQueryHandler(handle_admin_menu_callback))
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("getgroupid", cmd_getgroupid))
    app.add_handler(CommandHandler("getid", cmd_getid))
    app.add_handler(CommandHandler("startsession", cmd_startsession))
    app.add_handler(CommandHandler("endsession", cmd_endsession))
    app.add_handler(CommandHandler("summary", cmd_summary))
    app.add_handler(CommandHandler("getdroplist", cmd_getdroplist))
    app.add_handler(CommandHandler("export", cmd_export))
    app.add_handler(CommandHandler("points", cmd_points))
    app.add_handler(CommandHandler("mydrops", cmd_mydrops))
    app.add_handler(CommandHandler("myxid", cmd_myxid))
    app.add_handler(CommandHandler("changexid", cmd_changexid))
    app.add_handler(CommandHandler("approvegroup", cmd_approvegroup))
    app.add_handler(CommandHandler("approve", cmd_approve))
    app.add_handler(CommandHandler("unapprove", cmd_unapprove))
    app.add_handler(CommandHandler("audit", cmd_audit))
    app.add_handler(CommandHandler("signout", cmd_signout))
    app.add_handler(CommandHandler("stopsignout", cmd_stopsignout))
    app.add_handler(CommandHandler("multiplelinks", cmd_multiplelinks))
    app.add_handler(CommandHandler("resetdata", cmd_resetdata))
    app.add_handler(CommandHandler("viewpending", cmd_viewpending))
    app.add_handler(CommandHandler("unban", cmd_unban))
    app.add_handler(CommandHandler("notify", cmd_notify))
    app.add_handler(CommandHandler("sessionhistory", cmd_sessionhistory))
    app.add_handler(CommandHandler("kickdefaulters", cmd_kickdefaulters))
    app.add_handler(CommandHandler("warnuser", cmd_warnuser))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("setreminder", cmd_setreminder))
    app.add_handler(CommandHandler("addpoints", cmd_addpoints))
    app.add_handler(CommandHandler("sr", cmd_sr))
    app.add_handler(CommandHandler("er", cmd_er))
    app.add_handler(CommandHandler("defaulters", cmd_defaulters))
    app.add_handler(CommandHandler("banuser", cmd_banuser))
    app.add_handler(CommandHandler("kickuser", cmd_kickuser))
    app.add_handler(CommandHandler("manual", cmd_manual))
    app.add_handler(CommandHandler("rules", cmd_rules))
    app.add_handler(CommandHandler("leaderboard", cmd_leaderboard))
    app.add_handler(CommandHandler("userpoint", cmd_userpoint))
    app.add_handler(CommandHandler("clearsession", cmd_clearsession))
    app.add_handler(CommandHandler("bandefaulters", cmd_bandefaulters))
    app.add_handler(CommandHandler("fakedone", cmd_fakedone))

    app.add_handler(CommandHandler("settopicmode", cmd_settopicmode))
    # Topic admin command
    app.add_handler(CommandHandler("topics", cmd_topics))

    # Topic admin controls
    # Topic management commands (admin-only)
    app.add_handler(CommandHandler("approvetopic", cmd_approve_topic))
    app.add_handler(CommandHandler("unapprovetopic", cmd_unapprove_topic))
    app.add_handler(CommandHandler("topicmode", cmd_topic_mode))
    app.add_handler(CommandHandler("setsignouttopic", cmd_set_signout_topic))
    app.add_handler(CommandHandler("deletetopic", cmd_deletetopic))


    app.add_handler(CallbackQueryHandler(admin_manage_topic, pattern=r"^topic_manage:"))
    app.add_handler(CallbackQueryHandler(admin_approve_topic, pattern=r"^topic_approve:"))
    app.add_handler(CallbackQueryHandler(admin_unapprove_topic, pattern=r"^topic_unapprove:"))
    app.add_handler(CallbackQueryHandler(admin_set_topic_mode, pattern=r"^topic_mode:"))
    app.add_handler(CallbackQueryHandler(admin_set_links_prompt, pattern=r"^topic_set_links:"))
    app.add_handler(CallbackQueryHandler(admin_confirm_links_mode, pattern=r"^topic_mode:\d+:links:"))
    app.add_handler(CallbackQueryHandler(admin_set_signout_topic, pattern=r"^topic_set_signout:"))
    app.add_handler(CommandHandler("settopicname", cmd_settopicname))
    app.add_handler(CommandHandler("deletetopic", cmd_deletetopic))
    app.add_handler(CommandHandler("setdefaultmode", cmd_setdefaultmode))



    # Message handler for drops & done
    app.add_handler(MessageHandler(filters.ALL & (~filters.COMMAND), handle_new_message))
    # Chat member updates to detect being added to groups 
    app.add_handler(ChatMemberHandler(my_chat_member_update, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(ChatMemberHandler(handle_member_update, ChatMemberHandler.CHAT_MEMBER))

    
    
    # --- Startup callback ---
    app.post_init = on_startup

    async def shutdown(app):
        for task in list(REMINDER_TASKS.values()):
            task.cancel()

    app.post_shutdown = shutdown
    return app


async def unban_expired():
    """Background task: automatically unban users after temporary bans expire."""
    while True:
        try:
            now = datetime.now(timezone.utc)
            now_iso = now.isoformat()

            async with aiosqlite.connect(DB_FILE, timeout=30) as db:
                # Get all bans that have expired
                cur = await db.execute(
                    "SELECT chat_id, tg_id, unban_time FROM temp_bans WHERE unban_time < ?",
                    (now_iso,)
                )
                rows = await cur.fetchall()

                for chat_id, tg_id, unban_time in rows:
                    try:
                        expiry = datetime.fromisoformat(unban_time)
                    except Exception:
                        continue

                    if expiry <= now:
                        try:
                            # ✅ New permission style (Telegram Bot API 9.0+)
                            perms = ChatPermissions(
                                can_send_messages=True,
                                can_send_audios=False,
                                can_send_documents=True,
                                can_send_photos=True,
                                can_send_videos=True,
                                can_send_video_notes=False,
                                can_send_voice_notes=False,
                                can_send_polls=False,
                                can_send_other_messages=True,
                                can_add_web_page_previews=False,
                                can_invite_users=False,
                                can_pin_messages=False,
                               can_manage_topics=False,
                            )

                            bot = Bot(token=BOT_TOKEN)

                            # ✅ Use ban_chat_member(False) alternative — restrict = unrestrict
                            await bot.restrict_chat_member(
                                chat_id=chat_id,
                                user_id=tg_id,
                                permissions=perms
                            )

                            await db.execute(
                                "DELETE FROM temp_bans WHERE chat_id=? AND tg_id=?",
                                (chat_id, tg_id)
                            )
                            await db.commit()

                            group_title = await get_group_title(chat_id)

                            await safe_send_dm(
                                bot,
                                tg_id,
                                f"✅ Your temporary ban in group '{group_title}' (ID {chat_id}) has expired. You can now participate again.",
                                group_id=chat_id
                            )

                            logger.info(f"✅ Unbanned {tg_id} in {chat_id} (expired ban)")
                        except Exception as e:
                            logger.error(f"Error unbanning {tg_id} in {chat_id}: {e}")

        except Exception as e:
            logger.error(f"Unban worker error: {e}")

        await asyncio.sleep(60)


if __name__ == "__main__":
    app = build_app()
    logger.info("Running bot...")
    app.run_polling()