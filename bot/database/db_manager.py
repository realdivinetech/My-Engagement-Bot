"""
Database manager for the engagement bot.
Handles all database operations using aiosqlite.
"""

import aiosqlite
import logging
from typing import Dict, List, Optional, Any
import random
from .models import Session as SessionModel
import os
from .db import migrate_db

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manages all database operations for the engagement bot."""

    # Warning system helpers
    async def add_warning(self, chat_id: int, tg_id: int, reason: str = "") -> int:
        """Add a warning for a user. Returns new warning count."""
        try:
            async with aiosqlite.connect(self.db_path, uri=self._db_uri) as db:
                await db.execute(
                    "INSERT INTO warnings (chat_id, tg_id, reason) VALUES (?, ?, ?)",
                    (chat_id, tg_id, reason),
                )
                await db.commit()
                async with db.execute(
                    "SELECT COUNT(*) FROM warnings WHERE chat_id = ? AND tg_id = ?",
                    (chat_id, tg_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error adding warning: {e}")
            return 0

    async def get_warnings(self, chat_id: int, tg_id: int) -> int:
        """Get warning count for a user."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM warnings WHERE chat_id = ? AND tg_id = ?",
                    (chat_id, tg_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting warnings: {e}")
            return 0

    async def remove_warning(self, chat_id: int, tg_id: int) -> int:
        """Remove one warning for a user. Returns new warning count."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT id FROM warnings WHERE chat_id = ? AND tg_id = ? ORDER BY timestamp ASC LIMIT 1",
                    (chat_id, tg_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        await db.execute("DELETE FROM warnings WHERE id = ?", (row[0],))
                        await db.commit()
                async with db.execute(
                    "SELECT COUNT(*) FROM warnings WHERE chat_id = ? AND tg_id = ?",
                    (chat_id, tg_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error removing warning: {e}")
            return 0

    async def clear_warnings(self, chat_id: int, tg_id: int) -> None:
        """Remove all warnings for a user."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "DELETE FROM warnings WHERE chat_id = ? AND tg_id = ?",
                    (chat_id, tg_id),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error clearing warnings: {e}")

    def __init__(self, db_path: str = "./data/bot.db"):
        # Normalize in-memory path to a temp file for test stability
        if db_path == ":memory:":
            try:
                os.makedirs("./data", exist_ok=True)
                self.db_path = os.path.join("./data", "test_tmp.db")
            except Exception:
                self.db_path = "test_tmp.db"
            self._db_uri = False
        else:
            self.db_path = db_path
            self._db_uri = False
        self._migrated = False

    async def init_db(self):
        """Initialize database using migration scripts in `migrations/`."""
        try:
            # Use the migrations runner to apply changes in an idempotent way
            await migrate_db(self.db_path)
            logger.info("Database migrations applied successfully")

        except Exception as e:
            logger.error(f"Error initializing database via migrations: {e}")
            raise

    async def get_pending_xid_changes(self) -> List[Dict[str, Any]]:
        """Return list of users with pending XID changes."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT tg_id, tg_username, x_username, pending_x FROM xid_map WHERE pending_x IS NOT NULL AND TRIM(pending_x) <> ''"
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting pending XID changes: {e}")
            return []

    async def approve_xid_change(self, tg_id: int) -> Optional[str]:
        """Approve pending XID for a user; returns new xid or None if none pending."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT pending_x FROM xid_map WHERE tg_id = ?", (tg_id,)
                ) as cursor:
                    row = await cursor.fetchone()
            if not row or not row[0]:
                return None
            pending = row[0].lstrip("@")
            # Prevent approval if handle is already mapped to another TG id
            try:
                other = await self.get_tg_by_xid(pending)
            except Exception:
                other = None
            if other is not None and int(other) != int(tg_id):
                return None
            await db.execute(
                "UPDATE xid_map SET x_username = ?, pending_x = NULL WHERE tg_id = ?",
                (f"@{pending}", tg_id),
            )
            await db.commit()
            return f"@{pending}"
        except Exception as e:
            logger.error(f"Error approving XID change for {tg_id}: {e}")
            return None

    async def deny_xid_change(self, tg_id: int) -> Optional[str]:
        """Deny pending XID change; returns denied xid or None."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT pending_x FROM xid_map WHERE tg_id = ?", (tg_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                if not row or not row[0]:
                    return None
                pending = row[0]
                await db.execute(
                    "UPDATE xid_map SET pending_x = NULL WHERE tg_id = ?", (tg_id,)
                )
                await db.commit()
                return pending
        except Exception as e:
            logger.error(f"Error denying XID change for {tg_id}: {e}")
            return None

    async def get_tg_by_xid(self, x_username: str) -> Optional[int]:
        """Return tg_id mapped to given X username from xid_map (case-insensitive)."""
        try:
            if not x_username:
                return None
            handle = x_username.strip().lstrip("@")
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT tg_id FROM xid_map WHERE LOWER(REPLACE(x_username,'@','')) = ?",
                    (handle.lower(),),
                ) as cursor:
                    row = await cursor.fetchone()
                    return int(row[0]) if row and row[0] is not None else None
        except Exception as e:
            logger.error(f"Error looking up tg by xid '{x_username}': {e}")
            return None

    async def get_reputation_score(self, tg_id: int) -> int:
        """Get reputation score from reputation table; fallback to users.points."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT score FROM reputation WHERE tg_id = ?", (tg_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                    if row and row[0] is not None:
                        return int(row[0])
                async with db.execute(
                    "SELECT points FROM users WHERE tg_id = ?", (tg_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                    return int(row[0]) if row and row[0] is not None else 0
        except Exception as e:
            logger.error(f"Error getting reputation score: {e}")
            return 0

    async def add_reputation_points(self, tg_id: int, delta: int) -> int:
        """Add points to reputation table (create if missing) and return new score."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT score FROM reputation WHERE tg_id = ?", (tg_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                old = int(row[0]) if row and row[0] is not None else 0
                new_score = old + delta
                if row:
                    await db.execute(
                        "UPDATE reputation SET score = ?, last_updated = CURRENT_TIMESTAMP WHERE tg_id = ?",
                        (new_score, tg_id),
                    )
                else:
                    await db.execute(
                        "INSERT INTO reputation (tg_id, score) VALUES (?, ?)",
                        (tg_id, new_score),
                    )
                await db.commit()
                return new_score
        except Exception as e:
            logger.error(f"Error updating reputation for {tg_id}: {e}")
            return 0

    # Group methods
    async def add_group(self, chat_id: int, title: str) -> None:
        """Add a new group."""
        try:
            async with aiosqlite.connect(self.db_path, uri=self._db_uri) as db:
                await db.execute(
                    "INSERT OR IGNORE INTO groups (chat_id, title) VALUES (?, ?)",
                    (chat_id, title),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error adding group: {e}")
            raise

    async def is_group_approved(self, chat_id: int) -> bool:
        """Return True if group is approved/authorized to use the bot."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COALESCE(approved, 0) FROM groups WHERE chat_id = ?",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return bool(row[0]) if row is not None else False
        except Exception as e:
            logger.error(f"Error checking group approval: {e}")
            return False

    async def set_group_approved(self, chat_id: int, approved: bool = True) -> None:
        """Approve or revoke group authorization."""
        try:
            async with aiosqlite.connect(self.db_path, uri=self._db_uri) as db:
                await db.execute(
                    "UPDATE groups SET approved = ?, mode = COALESCE(mode, 'session') WHERE chat_id = ?",
                    (1 if approved else 0, chat_id),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error setting group approval: {e}")
            raise

    async def get_group(self, chat_id: int) -> Optional[Dict[str, Any]]:
        """Get group information."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM groups WHERE chat_id = ?", (chat_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting group: {e}")
            return None

    async def get_all_groups(self) -> List[Dict[str, Any]]:
        """Return all registered groups with their titles."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT chat_id, title FROM groups ORDER BY title ASC"
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error listing groups: {e}")
            return []

    async def ensure_group_subscriptions_table(self) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_subscriptions (
                        chat_id INTEGER PRIMARY KEY,
                        status TEXT DEFAULT 'trial',
                        trial_started_at TEXT,
                        active_until TEXT
                    )
                    """
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error ensuring group_subscriptions table: {e}")

    async def start_group_trial(self, chat_id: int) -> bool:
        try:
            from datetime import datetime, timezone
            await self.ensure_group_subscriptions_table()
            now = datetime.now(timezone.utc).isoformat()
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "INSERT INTO group_subscriptions (chat_id, status, trial_started_at) VALUES (?, 'trial', ?) ON CONFLICT(chat_id) DO UPDATE SET status='trial', trial_started_at=excluded.trial_started_at",
                    (chat_id, now),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error starting trial for group {chat_id}: {e}")
            return False

    async def activate_group_subscription(self, chat_id: int, months: int = 1) -> bool:
        try:
            from datetime import datetime, timedelta, timezone
            await self.ensure_group_subscriptions_table()
            until = (datetime.now(timezone.utc) + timedelta(days=30 * max(1, months))).isoformat()
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "INSERT INTO group_subscriptions (chat_id, status, active_until) VALUES (?, 'active', ?) ON CONFLICT(chat_id) DO UPDATE SET status='active', active_until=excluded.active_until",
                    (chat_id, until),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error activating subscription for group {chat_id}: {e}")
            return False

    async def is_group_subscription_active(self, chat_id: int) -> bool:
        try:
            from datetime import datetime, timezone, timedelta
            await self.ensure_group_subscriptions_table()
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT status, trial_started_at, active_until FROM group_subscriptions WHERE chat_id = ?",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    if not row:
                        return False
                    status = (row["status"] or "").lower()
                    trial_started = row["trial_started_at"]
                    active_until = row["active_until"]
                    now = datetime.now(timezone.utc)
                    if status == "active" and active_until:
                        try:
                            return datetime.fromisoformat(active_until) > now
                        except Exception:
                            return True
                    if status == "trial" and trial_started:
                        try:
                            ts = datetime.fromisoformat(trial_started)
                        except Exception:
                            return False
                        return (now - ts) <= timedelta(days=7)
                    return False
        except Exception as e:
            logger.error(f"Error checking subscription for group {chat_id}: {e}")
            return False

    async def get_group_subscription_info(self, chat_id: int) -> Optional[Dict[str, Any]]:
        try:
            from datetime import datetime, timezone
            await self.ensure_group_subscriptions_table()
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT status, trial_started_at, active_until FROM group_subscriptions WHERE chat_id = ?",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting subscription info for group {chat_id}: {e}")
            return None

    async def set_group_registrar(self, chat_id: int, user_id: int) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("PRAGMA foreign_keys = ON")
                try:
                    await db.execute("ALTER TABLE groups ADD COLUMN registrar_id INTEGER")
                except Exception:
                    pass
                await db.execute(
                    "UPDATE groups SET registrar_id = ? WHERE chat_id = ?",
                    (user_id, chat_id),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error setting registrar for group {chat_id}: {e}")
            return False

    async def get_group_registrar(self, chat_id: int) -> Optional[int]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                try:
                    await db.execute("ALTER TABLE groups ADD COLUMN registrar_id INTEGER")
                except Exception:
                    pass
                async with db.execute(
                    "SELECT registrar_id FROM groups WHERE chat_id = ?",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return int(row[0]) if row and row[0] is not None else None
        except Exception as e:
            logger.error(f"Error getting registrar for group {chat_id}: {e}")
            return None

    async def set_group_free_mode(self, chat_id: int, enabled: bool) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                try:
                    await db.execute("ALTER TABLE groups ADD COLUMN free_mode INTEGER DEFAULT 0")
                except Exception:
                    pass
                await db.execute(
                    "UPDATE groups SET free_mode = ? WHERE chat_id = ?",
                    (1 if enabled else 0, chat_id),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error setting free mode for group {chat_id}: {e}")
            return False

    async def is_group_free_mode(self, chat_id: int) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                try:
                    await db.execute("ALTER TABLE groups ADD COLUMN free_mode INTEGER DEFAULT 0")
                except Exception:
                    pass
                async with db.execute(
                    "SELECT COALESCE(free_mode, 0) FROM groups WHERE chat_id = ?",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return bool(row[0]) if row is not None else False
        except Exception as e:
            logger.error(f"Error checking free mode for group {chat_id}: {e}")
            return False

    async def update_group_settings(
        self, chat_id: int, settings: Dict[str, Any]
    ) -> None:
        """Update group settings."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                allowed = {
                    "title",
                    "approved",
                    "active",
                    "mode",
                    "fine_amount",
                    "drop_payment_amount",
                    "max_drops_per_session",
                    "session_timeout",
                    "signout_topic_id",
                }
                set_clauses = []
                values = []
                for key, value in settings.items():
                    if key in allowed:
                        set_clauses.append(f"{key} = ?")
                        values.append(value)
                if not set_clauses:
                    return
                values.append(chat_id)
                query = f"UPDATE groups SET {', '.join(set_clauses)} WHERE chat_id = ?"
                await db.execute(query, values)
                await db.commit()
        except Exception as e:
            logger.error(f"Error updating group settings: {e}")
            raise

    # Topic methods
    async def create_topic(
        self,
        topic_id: int,
        group_id: int,
        topic_name: str = "",
        mode: str = "session",
        approved: bool = False,
    ) -> None:
        """Create a new topic."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """INSERT OR REPLACE INTO topics 
                       (topic_id, group_id, topic_name, mode, approved) 
                       VALUES (?, ?, ?, ?, ?)""",
                    (topic_id, group_id, topic_name, mode, approved),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error creating topic: {e}")
            raise

    async def get_topic(self, topic_id: int, group_id: int) -> Optional[Dict[str, Any]]:
        """Get topic information."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM topics WHERE topic_id = ? AND group_id = ?",
                    (topic_id, group_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting topic: {e}")
            return None

    async def get_group_topics(self, group_id: int) -> List[Dict[str, Any]]:
        """Get all topics for a group."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM topics WHERE group_id = ? ORDER BY topic_id",
                    (group_id,),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting group topics: {e}")
            return []

    async def update_topic_mode(self, topic_id: int, group_id: int, mode: str) -> None:
        """Update topic mode."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE topics SET mode = ? WHERE topic_id = ? AND group_id = ?",
                    (mode, topic_id, group_id),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error updating topic mode: {e}")
            raise

    async def approve_topic(self, topic_id: int, approved: bool = True) -> None:
        """Approve or unapprove a topic."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE topics SET approved = ? WHERE topic_id = ?",
                    (approved, topic_id),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error approving topic: {e}")
            raise

    async def get_accepted_drops_in_topic(self, chat_id: int, topic_id: int) -> int:
        """Return count of accepted drops for a given topic in a group."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM drops WHERE chat_id = ? AND topic_id = ? AND accepted = 1",
                    (chat_id, topic_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error counting accepted drops in topic: {e}")
            return 0

    async def get_accepted_drops_in_group(self, chat_id: int) -> int:
        """Return count of accepted drops in the main group (non-topic messages)."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM drops WHERE chat_id = ? AND (topic_id IS NULL OR topic_id = 0) AND accepted = 1",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error counting accepted drops in group: {e}")
            return 0

    async def set_signout_topic(self, group_id: int, topic_id: int) -> None:
        """Set signout topic for a group."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE groups SET signout_topic_id = ? WHERE chat_id = ?",
                    (topic_id, group_id),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error setting signout topic: {e}")
            raise

    # User methods
    async def add_user(
        self, tg_id: int, tg_username: str = "", x_username: str = ""
    ) -> None:
        """Add a new user."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """INSERT OR REPLACE INTO users (tg_id, tg_username, x_username) 
                       VALUES (?, ?, ?)""",
                    (tg_id, tg_username, x_username),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error adding user: {e}")
            raise

    async def get_user_points(self, tg_id: int) -> int:
        """Get user points."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT points FROM users WHERE tg_id = ?", (tg_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting user points: {e}")
            return 0

    async def set_user_x_username(self, tg_id: int, x_username: str) -> None:
        """Set user's X username."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "INSERT OR REPLACE INTO users (tg_id, x_username) VALUES (?, ?)",
                    (tg_id, x_username),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error setting user X username: {e}")
            raise

    async def get_user_drops(self, tg_id: int) -> List[Dict[str, Any]]:
        """Get user's drops."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM drops WHERE tg_id = ? ORDER BY timestamp DESC",
                    (tg_id,),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting user drops: {e}")
            return []

    async def get_user_drops_scoped(
        self, chat_id: int, tg_id: int, limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Get user's drops scoped to a chat with a limit."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                # Aggregate reaction count and return accepted flag
                async with db.execute(
                    """
                    SELECT d.id, d.chat_id, d.topic_id, d.link, d.timestamp, d.tg_username, d.x_username,
                           d.accepted,
                           COALESCE((SELECT COUNT(*) FROM reactions r WHERE r.drop_id = d.id), 0) AS reaction_count
                    FROM drops d
                    WHERE d.chat_id = ? AND d.tg_id = ?
                    ORDER BY d.timestamp DESC
                    LIMIT ?
                    """,
                    (chat_id, tg_id, limit),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting scoped user drops: {e}")
            return []

    async def get_user_data(self, chat_id: int, tg_id: int) -> Optional[Dict[str, Any]]:
        """Get user data including tg_username and x_username from xid_map; returns None if not found."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT xm.tg_id, xm.tg_username, xm.x_username FROM xid_map xm WHERE xm.tg_id = ?",
                    (tg_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting user data: {e}")
            return None

    async def update_user_data(
        self, chat_id: int, tg_id: int, data: Dict[str, Any]
    ) -> None:
        """Update user data (supports tg_username and x_username) in xid_map."""
        try:
            tg_username = data.get("tg_username")
            x_username = data.get("twitter_handle") or data.get("x_username")
            async with aiosqlite.connect(self.db_path) as db:
                # Ensure record exists
                await db.execute(
                    "INSERT OR IGNORE INTO xid_map (tg_id, tg_username, x_username) VALUES (?, ?, ?)",
                    (tg_id, tg_username, x_username),
                )
                # Build updates
                sets = []
                vals = []
                if tg_username is not None:
                    sets.append("tg_username = ?")
                    vals.append(tg_username)
                if x_username is not None:
                    sets.append("x_username = ?")
                    vals.append(x_username)
                if sets:
                    vals.append(tg_id)
                    await db.execute(
                        f"UPDATE xid_map SET {', '.join(sets)} WHERE tg_id = ?", vals
                    )
                await db.commit()
        except Exception as e:
            logger.error(f"Error updating user data: {e}")
            raise

    async def set_pending_xid(self, tg_id: int, tg_username: str, new_xid: str) -> None:
        try:
            new_xid = new_xid.lstrip("@") if new_xid else new_xid
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "INSERT OR IGNORE INTO xid_map (tg_id, tg_username, x_username, pending_x) VALUES (?, ?, ?, ?)",
                    (tg_id, tg_username or "", None, f"@{new_xid}"),
                )
                await db.execute(
                    "UPDATE xid_map SET pending_x = ? WHERE tg_id = ?",
                    (f"@{new_xid}", tg_id),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error setting pending XID: {e}")
            raise

    async def approve_pending_xid(self, tg_id: int) -> Optional[str]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT pending_x FROM xid_map WHERE tg_id = ?", (tg_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                if not row or not row[0]:
                    return None
                pending = row[0]
                await db.execute(
                    "UPDATE xid_map SET x_username = ?, pending_x = NULL WHERE tg_id = ?",
                    (pending, tg_id),
                )
                await db.commit()
                return pending
        except Exception as e:
            logger.error(f"Error approving pending XID: {e}")
            raise

    async def deny_pending_xid(self, tg_id: int) -> Optional[str]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT pending_x FROM xid_map WHERE tg_id = ?", (tg_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                if not row or not row[0]:
                    return None
                pending = row[0]
                await db.execute(
                    "UPDATE xid_map SET pending_x = NULL WHERE tg_id = ?", (tg_id,)
                )
                await db.commit()
                return pending
        except Exception as e:
            logger.error(f"Error denying pending XID: {e}")
            raise

    async def list_pending_xid(self) -> List[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT tg_id, tg_username, pending_x FROM xid_map WHERE pending_x IS NOT NULL AND pending_x != '' ORDER BY tg_id"
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error listing pending XID: {e}")
            return []

    async def find_user_by_x_username(
        self, x_username: str
    ) -> Optional[Dict[str, Any]]:
        try:
            uname = (x_username or "").lstrip("@")
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT tg_id, tg_username, x_username FROM xid_map WHERE LOWER(REPLACE(x_username, '@', '')) = ?",
                    (uname.lower(),),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error finding user by X username: {e}")
            return None

    async def get_user_by_username(self, username: str) -> Optional[Dict[str, Any]]:
        """Get user record by Telegram username (case-insensitive). Returns dict or None."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT tg_id, tg_username, x_username FROM xid_map WHERE LOWER(tg_username) = ?",
                    (username.lower(),),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting user by username: {e}")
            return None

    async def get_user_by_id(self, tg_id: int) -> Optional[Dict[str, Any]]:
        """Get user record by Telegram ID from xid_map. Returns dict or None."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT tg_id, tg_username, x_username FROM xid_map WHERE tg_id = ?",
                    (tg_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting user by id: {e}")
            return None

    async def find_user_by_username(
        self, chat_id: int, username: str
    ) -> Optional[Dict[str, Any]]:
        """Find user by Telegram username; returns a dict with user_id and tg_username."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT tg_id AS user_id, tg_username FROM xid_map WHERE LOWER(tg_username) = ?",
                    (username.lower(),),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error finding user by username: {e}")
            return None

    async def get_leaderboard(
        self, chat_id: int, limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Get leaderboard for a chat."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    """SELECT u.tg_username as username, u.points 
                       FROM users u 
                       JOIN drops d ON u.tg_id = d.tg_id 
                       WHERE d.chat_id = ? 
                       GROUP BY u.tg_id 
                       ORDER BY u.points DESC 
                       LIMIT ?""",
                    (chat_id, limit),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting leaderboard: {e}")
            return []

    async def get_user_total_drops(self, chat_id: int, tg_id: int) -> int:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM drops WHERE chat_id = ? AND tg_id = ?",
                    (chat_id, tg_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting user total drops: {e}")
            return 0

    async def get_user_total_reactions(self, chat_id: int, tg_id: int) -> int:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    """
                    SELECT COUNT(*) FROM reactions r
                    JOIN drops d ON r.drop_id = d.id
                    WHERE d.chat_id = ? AND r.reacted_by_tg_id = ?
                    """,
                    (chat_id, tg_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting user total reactions: {e}")
            return 0

    async def get_active_bans(self, chat_id: int) -> List[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT tg_id, tg_username, reason, timestamp FROM bans WHERE chat_id = ? AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)",
                    (chat_id,),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting active bans: {e}")
            return []

    async def get_ban_history(
        self, chat_id: int, limit: int = 50
    ) -> List[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT tg_id, tg_username, reason, timestamp FROM bans WHERE chat_id = ? ORDER BY timestamp DESC LIMIT ?",
                    (chat_id, limit),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting ban history: {e}")
            return []

    async def get_payment_history(
        self, chat_id: int, limit: int = 25
    ) -> List[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT id, amount, currency, status, gateway, invoice_id, created_at FROM payments WHERE chat_id = ? ORDER BY created_at DESC LIMIT ?",
                    (chat_id, limit),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting payment history: {e}")
            return []

    async def create_payment(
        self,
        user_id: int,
        amount: float,
        gateway: str,
        invoice_id: str,
        purpose: str,
        chat_id: Optional[int] = None,
        session_id: Optional[int] = None,
        metadata: Optional[str] = None,
    ) -> int:
        """Create a payment record and return its id."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS payments (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        amount REAL NOT NULL,
                        currency TEXT DEFAULT 'USD',
                        gateway TEXT NOT NULL,
                        invoice_id TEXT UNIQUE,
                        status TEXT DEFAULT 'pending',
                        purpose TEXT NOT NULL,
                        chat_id INTEGER,
                        session_id INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        completed_at TIMESTAMP,
                        metadata TEXT
                    )
                    """
                )
                cursor = await db.execute(
                    """
                    INSERT INTO payments (user_id, amount, gateway, invoice_id, purpose, chat_id, session_id, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        amount,
                        gateway,
                        invoice_id,
                        purpose,
                        chat_id,
                        session_id,
                        metadata,
                    ),
                )
                pid = cursor.lastrowid
                await db.commit()
                return pid
        except Exception as e:
            logger.error(f"Error creating payment: {e}")
            raise

    async def update_payment_status(self, invoice_id: str, status: str) -> bool:
        """Update payment status by invoice_id."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE payments SET status = ?, completed_at = CASE WHEN ? = 'completed' THEN CURRENT_TIMESTAMP ELSE completed_at END WHERE invoice_id = ?",
                    (status, status, invoice_id),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating payment status: {e}")
            return False

    async def update_payment_metadata(self, invoice_id: str, metadata: str) -> bool:
        """Update payment metadata by invoice_id."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE payments SET metadata = ? WHERE invoice_id = ?",
                    (metadata, invoice_id),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating payment metadata: {e}")
            return False

    async def get_payment_by_identifier(self, identifier: str) -> Optional[Dict[str, Any]]:
        """Lookup payment by id or invoice_id."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                # Try numeric id
                try:
                    pid = int(identifier)
                    async with db.execute(
                        "SELECT * FROM payments WHERE id = ?", (pid,)
                    ) as cursor:
                        row = await cursor.fetchone()
                        if row:
                            return dict(row)
                except Exception:
                    pass
                # Fallback to invoice_id
                async with db.execute(
                    "SELECT * FROM payments WHERE invoice_id = ?",
                    (identifier,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error looking up payment by identifier: {e}")
            return None

    async def create_custom_bot_request(
        self,
        user_id: int,
        bot_name: str,
        superadmin_ids: str,
        amount: float = 20.0,
        superadmin_usernames: str = "",
        superadmin_ids_resolved: str = "",
    ) -> int:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS custom_bot_requests (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        bot_name TEXT NOT NULL,
                        superadmin_ids TEXT NOT NULL,
                        superadmin_usernames TEXT,
                        superadmin_ids_resolved TEXT,
                        amount REAL DEFAULT 20.0,
                        status TEXT DEFAULT 'awaiting_payment',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP
                    )
                    """
                )
                try:
                    db.row_factory = aiosqlite.Row
                    async with db.execute("PRAGMA table_info(custom_bot_requests)") as cursor:
                        cols = [row[1] for row in await cursor.fetchall()]
                    if "superadmin_usernames" not in cols:
                        await db.execute("ALTER TABLE custom_bot_requests ADD COLUMN superadmin_usernames TEXT")
                    if "superadmin_ids_resolved" not in cols:
                        await db.execute("ALTER TABLE custom_bot_requests ADD COLUMN superadmin_ids_resolved TEXT")
                except Exception:
                    pass
                cursor = await db.execute(
                    "INSERT INTO custom_bot_requests (user_id, bot_name, superadmin_ids, superadmin_usernames, superadmin_ids_resolved, amount) VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, bot_name, superadmin_ids, superadmin_usernames, superadmin_ids_resolved, amount),
                )
                rid = cursor.lastrowid
                await db.commit()
                return rid
        except Exception as e:
            logger.error(f"Error creating custom bot request: {e}")
            raise

    async def get_latest_custom_bot_request(self, user_id: int) -> Optional[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM custom_bot_requests WHERE user_id = ? ORDER BY created_at DESC LIMIT 1",
                    (user_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting latest custom bot request: {e}")
            return None

    async def set_custom_bot_request_status(self, request_id: int, status: str) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE custom_bot_requests SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (status, request_id),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating custom bot request status: {e}")
            return False

    # Pending paid drops queue
    async def add_pending_paid_drop(self, chat_id: int, user_id: int, link: str, invoice_id: Optional[str] = None) -> int:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS pending_paid_drops (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        link TEXT NOT NULL,
                        invoice_id TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        processed_at TIMESTAMP,
                        status TEXT DEFAULT 'queued'
                    )
                    """
                )
                cursor = await db.execute(
                    "INSERT INTO pending_paid_drops (chat_id, user_id, link, invoice_id) VALUES (?, ?, ?, ?)",
                    (chat_id, user_id, link, invoice_id),
                )
                rid = cursor.lastrowid
                await db.commit()
                return rid
        except Exception as e:
            logger.error(f"Error adding pending paid drop: {e}")
            raise

    async def get_pending_paid_drops_for_chat(self, chat_id: int, limit: int = 20) -> List[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM pending_paid_drops WHERE chat_id = ? AND status = 'queued' ORDER BY created_at ASC LIMIT ?",
                    (chat_id, limit),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting pending paid drops: {e}")
            return []

    async def mark_pending_paid_drop_processed(self, drop_queue_id: int) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE pending_paid_drops SET status = 'sent', processed_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (drop_queue_id,),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error marking pending paid drop processed: {e}")
            return False

    async def grant_paid_drop_permission(self, chat_id: int, user_id: int, count: int = 1) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS paid_drop_permissions (
                        chat_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        count INTEGER DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (chat_id, user_id)
                    )
                    """
                )
                await db.execute(
                    "INSERT INTO paid_drop_permissions (chat_id, user_id, count) VALUES (?, ?, ?) ON CONFLICT(chat_id, user_id) DO UPDATE SET count = count + excluded.count, updated_at = CURRENT_TIMESTAMP",
                    (chat_id, user_id, int(max(1, count))),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error granting paid drop permission: {e}")
            return False

    async def check_paid_drop_permission(self, chat_id: int, user_id: int) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT count FROM paid_drop_permissions WHERE chat_id = ? AND user_id = ?",
                    (chat_id, user_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return bool(row and (row[0] or 0) > 0)
        except Exception as e:
            logger.error(f"Error checking paid drop permission: {e}")
            return False

    async def use_paid_drop_permission(self, chat_id: int, user_id: int) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT count FROM paid_drop_permissions WHERE chat_id = ? AND user_id = ?",
                    (chat_id, user_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    current = int(row[0]) if row and row[0] is not None else 0
                if current <= 0:
                    return False
                await db.execute(
                    "UPDATE paid_drop_permissions SET count = ?, updated_at = CURRENT_TIMESTAMP WHERE chat_id = ? AND user_id = ?",
                    (current - 1, chat_id, user_id),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error consuming paid drop permission: {e}")
            return False

    async def get_recent_drop_permission_chat(self, user_id: int) -> Optional[int]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    """
                    SELECT chat_id FROM payments
                    WHERE user_id = ? AND purpose = 'drop_permission' AND status = 'completed'
                    ORDER BY COALESCE(completed_at, created_at) DESC
                    LIMIT 1
                    """,
                    (user_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return int(row[0]) if row and row[0] is not None else None
        except Exception as e:
            logger.error(f"Error getting recent drop permission chat: {e}")
            return None

    # Session/query helpers used by admin summary/export
    async def get_last_concluded_session(self, chat_id: int) -> Optional[int]:
        """Return the most recent concluded (inactive) session id for the chat, or None."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT id FROM sessions WHERE chat_id = ? AND active = 0 ORDER BY end_time DESC LIMIT 1",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else None
        except Exception as e:
            logger.error(f"Error getting last concluded session: {e}")
            return None

    async def get_last_concluded_session_obj(
        self, chat_id: int
    ) -> Optional[SessionModel]:
        """Return the most recent concluded (inactive) session as a `Session` dataclass, or None."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM sessions WHERE chat_id = ? AND active = 0 ORDER BY end_time DESC LIMIT 1",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return self._row_to_session(row) if row else None
        except Exception as e:
            logger.error(f"Error getting last concluded session object: {e}")
            return None

    async def get_drops_by_session(
        self, session_id: int, chat_id: int
    ) -> List[Dict[str, Any]]:
        """Return all drops for a given session and chat."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT id, session_id, chat_id, tg_id, tg_username, x_username, link, timestamp, accepted, accepted_at FROM drops WHERE session_id = ? AND chat_id = ? ORDER BY timestamp",
                    (session_id, chat_id),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting drops by session: {e}")
            return []

    async def get_all_droppers(self, session_id: int, chat_id: int) -> List[int]:
        """Return distinct user ids who dropped in the session."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT DISTINCT tg_id FROM drops WHERE session_id = ? AND chat_id = ?",
                    (session_id, chat_id),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [r[0] for r in rows]
        except Exception as e:
            logger.error(f"Error getting droppers for session: {e}")
            return []

    async def get_accepted_count_by_session(self, session_id: int, chat_id: int) -> int:
        """Return count of accepted drops for a session."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM drops WHERE session_id = ? AND chat_id = ? AND accepted = 1",
                    (session_id, chat_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting accepted count: {e}")
            return 0

    # Statistics methods
    async def get_user_count(self, chat_id: int) -> int:
        """Get total user count for a chat."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(DISTINCT tg_id) FROM drops WHERE chat_id = ?",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting user count: {e}")
            return 0

    # Signout / done table helpers

    async def get_user_signout(
        self, session_id: int, chat_id: int, tg_id: int
    ) -> Optional[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM done WHERE session_id = ? AND chat_id = ? AND tg_id = ?",
                    (session_id, chat_id, tg_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting user signout: {e}")
            return None

    async def add_signout(
        self, session_id: int, chat_id: int, tg_id: int, tg_username: str = None
    ) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "INSERT OR IGNORE INTO done (session_id, chat_id, tg_id, tg_username, timestamp) VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)",
                    (session_id, chat_id, tg_id, tg_username or ""),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error adding signout: {e}")
            return False

    async def get_session_signouts(
        self, session_id: int, chat_id: int
    ) -> List[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT tg_id, tg_username, timestamp FROM done WHERE session_id = ? AND chat_id = ?",
                    (session_id, chat_id),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting session signouts: {e}")
            return []

    async def delete_drops_by_session(self, session_id: int, chat_id: int) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "DELETE FROM drops WHERE session_id = ? AND chat_id = ?",
                    (session_id, chat_id),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error deleting drops by session: {e}")

    async def delete_signouts_by_session(self, session_id: int, chat_id: int) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "DELETE FROM done WHERE session_id = ? AND chat_id = ?",
                    (session_id, chat_id),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error deleting signouts by session: {e}")

    async def delete_reactions_by_chat(self, chat_id: int) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "DELETE FROM reactions WHERE drop_id IN (SELECT id FROM drops WHERE chat_id = ?)",
                    (chat_id,),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error deleting reactions by chat: {e}")

    async def prune_reactions_history(self, chat_id: int) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    DELETE FROM reactions AS r
                    WHERE EXISTS (
                        SELECT 1
                        FROM drops d
                        WHERE d.id = r.drop_id
                          AND d.chat_id = ?
                          AND r.reacted_at <= (
                              SELECT MAX(dd.accepted_at)
                              FROM drops dd
                              WHERE dd.tg_id = r.reacted_by_tg_id
                                AND dd.chat_id = d.chat_id
                                AND dd.topic_id = d.topic_id
                                AND dd.accepted = 1
                          )
                    )
                    """,
                    (chat_id,),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error pruning reactions history: {e}")

    async def delete_drops_by_chat(self, chat_id: int) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "DELETE FROM drops WHERE chat_id = ?",
                    (chat_id,),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error deleting drops by chat: {e}")

    async def delete_signouts_by_chat(self, chat_id: int) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "DELETE FROM done WHERE chat_id = ?",
                    (chat_id,),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error deleting signouts by chat: {e}")

    # Session lookup helpers
    async def get_active_session(
        self, chat_id: int, topic_id: int = None
    ) -> Optional[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                if topic_id:
                    async with db.execute(
                        "SELECT * FROM sessions WHERE chat_id = ? AND active = 1 AND topic_id = ? LIMIT 1",
                        (chat_id, topic_id),
                    ) as cursor:
                        row = await cursor.fetchone()
                else:
                    async with db.execute(
                        "SELECT * FROM sessions WHERE chat_id = ? AND active = 1 ORDER BY start_time DESC LIMIT 1",
                        (chat_id,),
                    ) as cursor:
                        row = await cursor.fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting active session: {e}")
            return None

    def _row_to_session(self, row: aiosqlite.Row) -> Optional[SessionModel]:
        """Convert a DB row to a `Session` dataclass instance."""
        if not row:
            return None
        data = dict(row)
        return SessionModel(
            id=data.get("id"),
            chat_id=data.get("chat_id"),
            chat_title=data.get("chat_title") or data.get("title") or "",
            start_time=data.get("start_time"),
            end_time=data.get("end_time"),
            active=bool(data.get("active")),
            signout_active=bool(data.get("signout_active")),
            signout_start=data.get("signout_start"),
            signout_end=data.get("signout_end"),
            start_message_id=data.get("start_message_id"),
            topic_id=data.get("topic_id"),
        )

    async def get_active_session_obj(
        self, chat_id: int, topic_id: int = None
    ) -> Optional[SessionModel]:
        """Return an active session as a `Session` dataclass (or None)."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                if topic_id:
                    async with db.execute(
                        "SELECT * FROM sessions WHERE chat_id = ? AND active = 1 AND topic_id = ? LIMIT 1",
                        (chat_id, topic_id),
                    ) as cursor:
                        row = await cursor.fetchone()
                else:
                    async with db.execute(
                        "SELECT * FROM sessions WHERE chat_id = ? AND active = 1 ORDER BY start_time DESC LIMIT 1",
                        (chat_id,),
                    ) as cursor:
                        row = await cursor.fetchone()
                return self._row_to_session(row) if row else None
        except Exception as e:
            logger.error(f"Error getting active session object: {e}")
            return None

    async def set_session_signout_active(
        self, session_id: int, chat_id: int, active: bool
    ) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                if active:
                    await db.execute(
                        "UPDATE sessions SET signout_active = 1, signout_start = CURRENT_TIMESTAMP WHERE id = ? AND chat_id = ?",
                        (session_id, chat_id),
                    )
                else:
                    await db.execute(
                        "UPDATE sessions SET signout_active = 0, signout_end = CURRENT_TIMESTAMP WHERE id = ? AND chat_id = ?",
                        (session_id, chat_id),
                    )
                await db.commit()
        except Exception as e:
            logger.error(f"Error setting signout active: {e}")

    async def get_active_sessions_count(self, chat_id: int) -> int:
        """Get active sessions count for a chat."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM sessions WHERE chat_id = ? AND active = TRUE",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting active sessions count: {e}")
            return 0

    async def get_total_drops_count(self, chat_id: int) -> int:
        """Get total drops count for a chat."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM drops WHERE chat_id = ?", (chat_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting total drops count: {e}")
            return 0

    async def get_pending_payments_count(self) -> int:
        """Get pending payments count."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM payments WHERE status = 'pending'"
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting pending payments count: {e}")
            return 0

    async def get_pending_payments(self) -> List[Dict[str, Any]]:
        """Get all pending payments."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM payments WHERE status = 'pending' ORDER BY created_at DESC"
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting pending payments: {e}")
            return []

    async def get_pending_payments_for_user(self, user_id: int) -> List[Dict[str, Any]]:
        """Get pending payments for a specific user."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM payments WHERE status = 'pending' AND user_id = ? ORDER BY created_at DESC",
                    (user_id,),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting user's pending payments: {e}")
            return []

    # duplicate removed: get_payment_by_identifier defined earlier

    async def get_user_balance(self, user_id: int) -> float:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS user_balances (
                        user_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                async with db.execute(
                    "SELECT balance FROM user_balances WHERE user_id = ?",
                    (user_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return float(row[0]) if row and row[0] is not None else 0.0
        except Exception as e:
            logger.error(f"Error getting user balance: {e}")
            return 0.0

    async def update_user_balance(self, user_id: int, delta: float, reason: str = "", metadata: str = "") -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS user_balances (
                        user_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS user_balance_ledger (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        delta REAL NOT NULL,
                        reason TEXT,
                        metadata TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    "INSERT INTO user_balances (user_id, balance) VALUES (?, COALESCE((SELECT balance FROM user_balances WHERE user_id = ?), 0) + ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?, updated_at = CURRENT_TIMESTAMP",
                    (user_id, user_id, delta, delta),
                )
                await db.execute(
                    "INSERT INTO user_balance_ledger (user_id, delta, reason, metadata) VALUES (?, ?, ?, ?)",
                    (user_id, delta, reason, metadata),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating user balance: {e}")
            return False

    # Admin balances and payouts
    async def get_admin_balance(self, admin_id: int) -> float:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS admin_balances (
                        admin_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                async with db.execute(
                    "SELECT balance FROM admin_balances WHERE admin_id = ?",
                    (admin_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return float(row[0]) if row and row[0] is not None else 0.0
        except Exception as e:
            logger.error(f"Error getting admin balance: {e}")
            return 0.0

    async def update_admin_balance(
        self, admin_id: int, delta: float, reason: str = "", metadata: str = ""
    ) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS admin_balances (
                        admin_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS admin_balance_ledger (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        admin_id INTEGER NOT NULL,
                        delta REAL NOT NULL,
                        reason TEXT,
                        metadata TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                # Upsert balance
                await db.execute(
                    "INSERT INTO admin_balances (admin_id, balance) VALUES (?, COALESCE((SELECT balance FROM admin_balances WHERE admin_id = ?), 0) + ?) ON CONFLICT(admin_id) DO UPDATE SET balance = balance + ?, updated_at = CURRENT_TIMESTAMP",
                    (admin_id, admin_id, delta, delta),
                )
                await db.execute(
                    "INSERT INTO admin_balance_ledger (admin_id, delta, reason, metadata) VALUES (?, ?, ?, ?)",
                    (admin_id, delta, reason, metadata),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating admin balance: {e}")
            return False

    async def get_group_balance(self, chat_id: int) -> float:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_balances (
                        chat_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                async with db.execute(
                    "SELECT balance FROM group_balances WHERE chat_id = ?",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return float(row[0]) if row and row[0] is not None else 0.0
        except Exception as e:
            logger.error(f"Error getting group balance: {e}")
            return 0.0

    async def update_group_balance(
        self, chat_id: int, delta: float, reason: str = "", metadata: str = ""
    ) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_balances (
                        chat_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_balance_ledger (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER NOT NULL,
                        delta REAL NOT NULL,
                        reason TEXT,
                        metadata TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    "INSERT INTO group_balances (chat_id, balance) VALUES (?, COALESCE((SELECT balance FROM group_balances WHERE chat_id = ?), 0) + ?) ON CONFLICT(chat_id) DO UPDATE SET balance = balance + ?, updated_at = CURRENT_TIMESTAMP",
                    (chat_id, chat_id, delta, delta),
                )
                await db.execute(
                    "INSERT INTO group_balance_ledger (chat_id, delta, reason, metadata) VALUES (?, ?, ?, ?)",
                    (chat_id, delta, reason, metadata),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating group balance: {e}")
            return False

    async def set_group_finance_admin(self, chat_id: int, admin_id: int) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_finance_admins (
                        chat_id INTEGER PRIMARY KEY,
                        admin_id INTEGER NOT NULL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    "INSERT INTO group_finance_admins (chat_id, admin_id) VALUES (?, ?) ON CONFLICT(chat_id) DO UPDATE SET admin_id = excluded.admin_id, updated_at = CURRENT_TIMESTAMP",
                    (chat_id, admin_id),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error setting group finance admin: {e}")
            return False

    async def get_group_finance_admin(self, chat_id: int) -> Optional[int]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_finance_admins (
                        chat_id INTEGER PRIMARY KEY,
                        admin_id INTEGER NOT NULL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                async with db.execute(
                    "SELECT admin_id FROM group_finance_admins WHERE chat_id = ?",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return int(row[0]) if row and row[0] is not None else None
        except Exception as e:
            logger.error(f"Error getting group finance admin: {e}")
            return None

    async def transfer_admin_to_group(self, admin_id: int, chat_id: int, amount: float) -> bool:
        try:
            if amount <= 0:
                return False
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS admin_balances (
                        admin_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS admin_balance_ledger (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        admin_id INTEGER NOT NULL,
                        delta REAL NOT NULL,
                        reason TEXT,
                        metadata TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_balances (
                        chat_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_balance_ledger (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER NOT NULL,
                        delta REAL NOT NULL,
                        reason TEXT,
                        metadata TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                async with db.execute(
                    "SELECT balance FROM admin_balances WHERE admin_id = ?",
                    (admin_id,),
                ) as cur:
                    row = await cur.fetchone()
                    current = float(row[0]) if row and row[0] is not None else 0.0
                if current < amount:
                    return False
                await db.execute(
                    "INSERT INTO admin_balances (admin_id, balance) VALUES (?, COALESCE((SELECT balance FROM admin_balances WHERE admin_id = ?), 0) - ?) ON CONFLICT(admin_id) DO UPDATE SET balance = balance - ?, updated_at = CURRENT_TIMESTAMP",
                    (admin_id, admin_id, amount, amount),
                )
                await db.execute(
                    "INSERT INTO admin_balance_ledger (admin_id, delta, reason, metadata) VALUES (?, ?, ?, ?)",
                    (admin_id, -amount, "transfer_admin_to_group", f"chat:{chat_id}"),
                )
                await db.execute(
                    "INSERT INTO group_balances (chat_id, balance) VALUES (?, COALESCE((SELECT balance FROM group_balances WHERE chat_id = ?), 0) + ?) ON CONFLICT(chat_id) DO UPDATE SET balance = balance + ?, updated_at = CURRENT_TIMESTAMP",
                    (chat_id, chat_id, amount, amount),
                )
                await db.execute(
                    "INSERT INTO group_balance_ledger (chat_id, delta, reason, metadata) VALUES (?, ?, ?, ?)",
                    (chat_id, amount, "transfer_admin_to_group", f"admin:{admin_id}"),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error transferring admin to group: {e}")
            return False

    async def transfer_group_to_admin(self, chat_id: int, admin_id: int, amount: float) -> bool:
        try:
            if amount <= 0:
                return False
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_balances (
                        chat_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS group_balance_ledger (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER NOT NULL,
                        delta REAL NOT NULL,
                        reason TEXT,
                        metadata TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS admin_balances (
                        admin_id INTEGER PRIMARY KEY,
                        balance REAL DEFAULT 0,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS admin_balance_ledger (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        admin_id INTEGER NOT NULL,
                        delta REAL NOT NULL,
                        reason TEXT,
                        metadata TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                async with db.execute(
                    "SELECT balance FROM group_balances WHERE chat_id = ?",
                    (chat_id,),
                ) as cur:
                    row = await cur.fetchone()
                    current = float(row[0]) if row and row[0] is not None else 0.0
                if current < amount:
                    return False
                await db.execute(
                    "INSERT INTO group_balances (chat_id, balance) VALUES (?, COALESCE((SELECT balance FROM group_balances WHERE chat_id = ?), 0) - ?) ON CONFLICT(chat_id) DO UPDATE SET balance = balance - ?, updated_at = CURRENT_TIMESTAMP",
                    (chat_id, chat_id, amount, amount),
                )
                await db.execute(
                    "INSERT INTO group_balance_ledger (chat_id, delta, reason, metadata) VALUES (?, ?, ?, ?)",
                    (chat_id, -amount, "transfer_group_to_admin", f"admin:{admin_id}"),
                )
                await db.execute(
                    "INSERT INTO admin_balances (admin_id, balance) VALUES (?, COALESCE((SELECT balance FROM admin_balances WHERE admin_id = ?), 0) + ?) ON CONFLICT(admin_id) DO UPDATE SET balance = balance + ?, updated_at = CURRENT_TIMESTAMP",
                    (admin_id, admin_id, amount, amount),
                )
                await db.execute(
                    "INSERT INTO admin_balance_ledger (admin_id, delta, reason, metadata) VALUES (?, ?, ?, ?)",
                    (admin_id, amount, "transfer_group_to_admin", f"chat:{chat_id}"),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error transferring group to admin: {e}")
            return False

    async def create_payout_request(
        self, admin_id: int, amount: float, wallet_address: str, currency: str = "USDT", network: str = "", chat_id: Optional[int] = None
    ) -> int:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS payouts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        admin_id INTEGER NOT NULL,
                        chat_id INTEGER,
                        amount REAL NOT NULL,
                        currency TEXT DEFAULT 'USDT',
                        wallet_address TEXT NOT NULL,
                        network TEXT,
                        status TEXT DEFAULT 'pending',
                        requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        approved_by TEXT,
                        tx_id TEXT
                    )
                    """
                )
                try:
                    await db.execute("ALTER TABLE payouts ADD COLUMN network TEXT")
                except Exception:
                    pass
                try:
                    await db.execute("ALTER TABLE payouts ADD COLUMN external_id TEXT")
                except Exception:
                    pass
                try:
                    await db.execute("ALTER TABLE payouts ADD COLUMN chat_id INTEGER")
                except Exception:
                    pass
                cursor = await db.execute(
                    "INSERT INTO payouts (admin_id, chat_id, amount, currency, wallet_address, network) VALUES (?, ?, ?, ?, ?, ?)",
                    (admin_id, chat_id, amount, currency, wallet_address, network),
                )
                pid = cursor.lastrowid
                await db.commit()
                return pid
        except Exception as e:
            logger.error(f"Error creating payout request: {e}")
            raise

    async def update_payout_status(
        self, payout_id: int, status: str, approved_by: Optional[str] = None, tx_id: Optional[str] = None, external_id: Optional[str] = None
    ) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE payouts SET status = ?, approved_by = COALESCE(?, approved_by), tx_id = COALESCE(?, tx_id), external_id = COALESCE(?, external_id) WHERE id = ?",
                    (status, approved_by, tx_id, external_id, payout_id),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error updating payout status: {e}")
            return False

    async def get_payouts_for_admin(self, admin_id: int, limit: int = 20) -> List[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM payouts WHERE admin_id = ? ORDER BY requested_at DESC LIMIT ?",
                    (admin_id, limit),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting payouts for admin: {e}")
            return []

    # Bot config key-value storage
    async def set_config_value(self, key: str, value: str) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "CREATE TABLE IF NOT EXISTS bot_config (key TEXT PRIMARY KEY, value TEXT)"
                )
                await db.execute(
                    "INSERT INTO bot_config (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, value),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error setting config {key}: {e}")
            return False

    async def get_config_value(self, key: str) -> Optional[str]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "CREATE TABLE IF NOT EXISTS bot_config (key TEXT PRIMARY KEY, value TEXT)"
                )
                async with db.execute(
                    "SELECT value FROM bot_config WHERE key = ?", (key,)
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else None
        except Exception as e:
            logger.error(f"Error getting config {key}: {e}")
            return None

    async def set_support_username(self, username: str) -> bool:
        return await self.set_config_value("support_username", username)

    async def get_support_username(self) -> Optional[str]:
        return await self.get_config_value("support_username")

    async def create_giveaway(self, chat_id: int, created_by: int, winners_count: int, amount_per_user: float, duration_minutes: int) -> Optional[int]:
        try:
            from datetime import datetime, timedelta, timezone
            ends_at = (datetime.now(timezone.utc) + timedelta(minutes=duration_minutes)).isoformat()
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS giveaways (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER NOT NULL,
                        created_by INTEGER NOT NULL,
                        winners_count INTEGER NOT NULL,
                        amount_per_user REAL NOT NULL,
                        duration_minutes INTEGER NOT NULL,
                        status TEXT DEFAULT 'active',
                        message_id INTEGER,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        ends_at TEXT
                    )
                    """
                )
                cur = await db.execute(
                    "INSERT INTO giveaways (chat_id, created_by, winners_count, amount_per_user, duration_minutes, status, ends_at) VALUES (?, ?, ?, ?, ?, 'active', ?)",
                    (chat_id, created_by, winners_count, amount_per_user, duration_minutes, ends_at),
                )
                await db.commit()
                return cur.lastrowid
        except Exception as e:
            logger.error(f"Error creating giveaway: {e}")
            return None

    async def set_giveaway_message_id(self, giveaway_id: int, message_id: int) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE giveaways SET message_id = ? WHERE id = ?",
                    (message_id, giveaway_id),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error setting giveaway message id: {e}")
            return False

    async def add_giveaway_participant(self, giveaway_id: int, user_id: int) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS giveaway_participants (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        giveaway_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        joined_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(giveaway_id, user_id)
                    )
                    """
                )
                try:
                    await db.execute(
                        "INSERT INTO giveaway_participants (giveaway_id, user_id) VALUES (?, ?)",
                        (giveaway_id, user_id),
                    )
                    await db.commit()
                    return True
                except Exception:
                    return False
        except Exception as e:
            logger.error(f"Error adding giveaway participant: {e}")
            return False

    async def get_giveaway(self, giveaway_id: int) -> Optional[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM giveaways WHERE id = ?",
                    (giveaway_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting giveaway: {e}")
            return None

    async def list_giveaway_participants(self, giveaway_id: int) -> list:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT user_id FROM giveaway_participants WHERE giveaway_id = ?",
                    (giveaway_id,),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [int(r[0]) for r in rows]
        except Exception as e:
            logger.error(f"Error listing giveaway participants: {e}")
            return []

    async def complete_giveaway(self, giveaway_id: int) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE giveaways SET status = 'completed' WHERE id = ?",
                    (giveaway_id,),
                )
                await db.commit()
                return True
        except Exception as e:
            logger.error(f"Error completing giveaway: {e}")
            return False

    async def get_user_registered_xid(self, user_id: int) -> Optional[str]:
        """Return registered X username for a user, or None."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT x_username FROM xid_map WHERE tg_id = ?", (user_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row and row[0] else None
        except Exception as e:
            logger.error(f"Error getting registered XID for {user_id}: {e}")
            return None

    async def record_scam_current(
        self,
        chat_id: int,
        session_id: Optional[int],
        dropper_tg_id: int,
        dropper_username: str,
        owner_tg_id: int,
        owner_username: Optional[str],
        x_username: Optional[str],
        reason: str,
    ) -> None:
        try:
            if not session_id:
                return
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS scam_current (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER,
                        session_id INTEGER,
                        dropper_tg_id INTEGER,
                        dropper_username TEXT,
                        owner_tg_id INTEGER,
                        owner_username TEXT,
                        x_username TEXT,
                        reason TEXT,
                        timestamp TEXT
                    )
                    """
                )
                await db.execute(
                    """
                    INSERT INTO scam_current (chat_id, session_id, dropper_tg_id, dropper_username, owner_tg_id, owner_username, x_username, reason, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """,
                    (
                        chat_id,
                        session_id,
                        dropper_tg_id,
                        dropper_username or "",
                        owner_tg_id,
                        owner_username or "",
                        x_username or "",
                        reason,
                    ),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error recording scam_current: {e}")

    async def record_deleted_link_current(
        self,
        chat_id: int,
        session_id: Optional[int],
        dropper_tg_id: int,
        dropper_username: str,
        x_username: Optional[str],
        link: str,
        reason: str,
        message_id: Optional[int] = None,
    ) -> None:
        try:
            if not session_id:
                return
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS deleted_links_current (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER,
                        session_id INTEGER,
                        dropper_tg_id INTEGER,
                        dropper_username TEXT,
                        x_username TEXT,
                        link TEXT,
                        reason TEXT,
                        message_id INTEGER,
                        timestamp TEXT
                    )
                    """
                )
                await db.execute(
                    """
                    INSERT INTO deleted_links_current (chat_id, session_id, dropper_tg_id, dropper_username, x_username, link, reason, message_id, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """,
                    (
                        chat_id,
                        session_id,
                        dropper_tg_id,
                        dropper_username or "",
                        (x_username or ""),
                        link,
                        reason,
                        message_id,
                    ),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error recording deleted_link_current: {e}")

    async def rollover_scam_to_last(self, session_id: int) -> int:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS scam_last (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER,
                        session_id INTEGER,
                        dropper_tg_id INTEGER,
                        dropper_username TEXT,
                        owner_tg_id INTEGER,
                        owner_username TEXT,
                        x_username TEXT,
                        reason TEXT,
                        timestamp TEXT
                    )
                    """
                )
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT DISTINCT chat_id FROM scam_current WHERE session_id = ?",
                    (session_id,),
                ) as cursor:
                    chat_rows = await cursor.fetchall()
                chat_ids = [r[0] for r in chat_rows] if chat_rows else []
                for cid in chat_ids:
                    await db.execute(
                        "DELETE FROM scam_last WHERE chat_id = ?",
                        (cid,),
                    )
                async with db.execute(
                    "SELECT chat_id, session_id, dropper_tg_id, dropper_username, owner_tg_id, owner_username, x_username, reason, timestamp FROM scam_current WHERE session_id = ?",
                    (session_id,),
                ) as cursor:
                    rows = await cursor.fetchall()
                inserted = 0
                for row in rows:
                    await db.execute(
                        """
                        INSERT INTO scam_last (chat_id, session_id, dropper_tg_id, dropper_username, owner_tg_id, owner_username, x_username, reason, timestamp)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            row[0],
                            row[1],
                            row[2],
                            row[3],
                            row[4],
                            row[5],
                            row[6],
                            row[7],
                            row[8],
                        ),
                    )
                    inserted += 1
                await db.execute(
                    "DELETE FROM scam_current WHERE session_id = ?",
                    (session_id,),
                )
                await db.commit()
                return inserted
        except Exception as e:
            logger.error(f"Error rolling over scam records for session {session_id}: {e}")
            return 0

    async def get_scam_last(self, chat_id: int) -> list:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS scam_last (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER,
                        session_id INTEGER,
                        dropper_tg_id INTEGER,
                        dropper_username TEXT,
                        owner_tg_id INTEGER,
                        owner_username TEXT,
                        x_username TEXT,
                        reason TEXT,
                        timestamp TEXT
                    )
                    """
                )
                async with db.execute(
                    "SELECT dropper_tg_id, dropper_username, owner_tg_id, owner_username, x_username, reason FROM scam_last WHERE chat_id = ? ORDER BY id DESC",
                    (chat_id,),
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting scam_last for chat {chat_id}: {e}")
            return []

    async def has_duplicate_drop(
        self, session_id: int, chat_id: int, status_id: str
    ) -> bool:
        """Check if a drop with given status_id already exists in session."""
        try:
            if not self._migrated:
                await migrate_db(self.db_path)
                self._migrated = True
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS drops (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id INTEGER,
                        chat_id INTEGER NOT NULL,
                        tg_id INTEGER NOT NULL,
                        tg_username TEXT,
                        x_username TEXT,
                        link TEXT NOT NULL,
                        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        message_id INTEGER,
                        topic_id INTEGER,
                        bot_message_id INTEGER,
                        accepted BOOLEAN DEFAULT FALSE,
                        accepted_at TIMESTAMP
                    )
                    """
                )
                async with db.execute(
                    "SELECT COUNT(*) FROM drops WHERE session_id = ? AND chat_id = ? AND link LIKE '%' || ?",
                    (session_id, chat_id, status_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return bool(row and int(row[0]) > 0)
        except Exception as e:
            logger.error(f"Error checking duplicate drop: {e}")
            return False

    # Session methods
    async def create_session(
        self, chat_id: int, chat_title: str, topic_id: int = None
    ) -> int:
        """Create a new session."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                while True:
                    sid = random.randint(10000000, 99999999)
                    async with db.execute(
                        "SELECT 1 FROM sessions WHERE id = ?", (sid,)
                    ) as cursor:
                        row = await cursor.fetchone()
                        if not row:
                            break
                await db.execute(
                    """INSERT INTO sessions (id, chat_id, chat_title, active, topic_id) 
                       VALUES (?, ?, ?, 1, ?)""",
                    (sid, chat_id, chat_title or "", topic_id),
                )
                await db.commit()
                return sid
        except Exception as e:
            logger.error(f"Error creating session: {e}")
            raise

    async def end_session(self, session_id: int) -> None:
        """End a session."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE sessions SET active = FALSE, end_time = CURRENT_TIMESTAMP WHERE id = ?",
                    (session_id,),
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error ending session: {e}")
            raise

    # Drop methods
    async def add_drop(
        self,
        session_id: int,
        chat_id: int,
        tg_id: int,
        tg_username: str,
        x_username: str,
        link: str,
        topic_id: int = None,
    ) -> int:
        """Add a new drop."""
        try:
            if not self._migrated:
                await migrate_db(self.db_path)
                self._migrated = True
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS drops (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id INTEGER,
                        chat_id INTEGER NOT NULL,
                        tg_id INTEGER NOT NULL,
                        tg_username TEXT,
                        x_username TEXT,
                        link TEXT NOT NULL,
                        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        message_id INTEGER,
                        topic_id INTEGER,
                        bot_message_id INTEGER,
                        accepted BOOLEAN DEFAULT FALSE,
                        accepted_at TIMESTAMP
                    )
                    """
                )
                cursor = await db.execute(
                    """INSERT INTO drops 
                       (session_id, chat_id, tg_id, tg_username, x_username, link, topic_id) 
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        session_id,
                        chat_id,
                        tg_id,
                        tg_username,
                        x_username,
                        link,
                        topic_id,
                    ),
                )
                drop_id = cursor.lastrowid
                await db.commit()
                return drop_id
        except Exception as e:
            logger.error(f"Error adding drop: {e}")
            raise

    async def add_drop_simple(
        self,
        chat_id: int,
        tg_id: int,
        tg_username: str,
        x_username: Optional[str],
        link: str,
        topic_id: Optional[int],
    ) -> int:
        """Add a drop without requiring a session_id; sets timestamp and status accepted by default."""
        try:
            async with aiosqlite.connect(self.db_path, uri=self._db_uri) as db:
                cursor = await db.execute(
                    """INSERT INTO drops (session_id, chat_id, tg_id, tg_username, x_username, link, topic_id, timestamp, accepted)
                        VALUES (NULL, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, 1)""",
                    (chat_id, tg_id, tg_username, x_username, link, topic_id),
                )
                drop_id = cursor.lastrowid
                await db.commit()
                return drop_id
        except Exception as e:
            logger.error(f"Error adding simple drop: {e}")
            raise

    async def update_drop(self, drop_id: int, fields: Dict[str, Any]) -> None:
        """Update drop record fields by id."""
        try:
            if not fields:
                return
            allowed = {
                "session_id",
                "chat_id",
                "tg_id",
                "tg_username",
                "x_username",
                "link",
                "timestamp",
                "message_id",
                "topic_id",
                "bot_message_id",
                "accepted",
                "accepted_at",
            }
            sets = []
            vals = []
            for k, v in fields.items():
                if k in allowed:
                    sets.append(f"{k} = ?")
                    vals.append(v)
            if not sets:
                return
            vals.append(drop_id)
            async with aiosqlite.connect(self.db_path, uri=self._db_uri) as db:
                await db.execute(
                    f"UPDATE drops SET {', '.join(sets)} WHERE id = ?", vals
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error updating drop {drop_id}: {e}")
            raise

    async def get_drop(self, drop_id: int) -> Optional[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path, uri=self._db_uri) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT id, chat_id, topic_id, tg_id, tg_username, x_username, link, accepted, accepted_at FROM drops WHERE id = ?",
                    (drop_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting drop {drop_id}: {e}")
            return None

    async def get_user_drop_count(
        self, session_id: int, chat_id: int, tg_id: int
    ) -> int:
        try:
            async with aiosqlite.connect(self.db_path, uri=self._db_uri) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM drops WHERE session_id = ? AND chat_id = ? AND tg_id = ?",
                    (session_id, chat_id, tg_id),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error counting user drops: {e}")
            return 0

    async def get_signout_active_session(
        self, chat_id: int
    ) -> Optional[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM sessions WHERE chat_id = ? AND signout_active = 1 ORDER BY signout_start DESC LIMIT 1",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return dict(row) if row else None
        except Exception as e:
            logger.error(f"Error getting signout-active session: {e}")
            return None

    async def get_signout_active_session_obj(
        self, chat_id: int
    ) -> Optional[SessionModel]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM sessions WHERE chat_id = ? AND signout_active = 1 ORDER BY signout_start DESC LIMIT 1",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return self._row_to_session(row) if row else None
        except Exception as e:
            logger.error(f"Error getting signout-active session object: {e}")
            return None
