"""
Database manager for the engagement bot.
Handles all database operations using aiosqlite.
"""

import aiosqlite
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime
import json

logger = logging.getLogger(__name__)

class DatabaseManager:
    """Manages all database operations for the engagement bot."""
    
    def __init__(self, db_path: str = "./data/bot.db"):
        self.db_path = db_path
        
    async def init_db(self):
        """Initialize database with all required tables."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                # Enable foreign keys
                await db.execute("PRAGMA foreign_keys = ON")
                
                # Groups table
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS groups (
                        chat_id INTEGER PRIMARY KEY,
                        title TEXT NOT NULL,
                        joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        approved BOOLEAN DEFAULT FALSE,
                        active BOOLEAN DEFAULT TRUE,
                        mode TEXT DEFAULT 'session',
                        fine_amount REAL DEFAULT 5.00,
                        drop_payment_amount REAL DEFAULT 6.00,
                        max_drops_per_session INTEGER DEFAULT 1,
                        session_timeout INTEGER DEFAULT 3600,
                        signout_topic_id INTEGER
                    )
                """)
                
                # Topics table
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS topics (
                        topic_id INTEGER,
                        group_id INTEGER,
                        topic_name TEXT DEFAULT '',
                        mode TEXT DEFAULT 'session',
                        approved BOOLEAN DEFAULT FALSE,
                        signout_topic_id INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (topic_id, group_id),
                        FOREIGN KEY (group_id) REFERENCES groups(chat_id)
                    )
                """)
                
                # Users table
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS users (
                        tg_id INTEGER PRIMARY KEY,
                        tg_username TEXT,
                        x_username TEXT,
                        points INTEGER DEFAULT 0,
                        joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                # Sessions table
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS sessions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER NOT NULL,
                        chat_title TEXT,
                        start_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        end_time TIMESTAMP,
                        active BOOLEAN DEFAULT TRUE,
                        signout_active BOOLEAN DEFAULT FALSE,
                        signout_start TIMESTAMP,
                        signout_end TIMESTAMP,
                        start_message_id INTEGER,
                        topic_id INTEGER,
                        FOREIGN KEY (chat_id) REFERENCES groups(chat_id)
                    )
                """)
                
                # Drops table
                await db.execute("""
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
                        accepted_at TIMESTAMP,
                        FOREIGN KEY (session_id) REFERENCES sessions(id),
                        FOREIGN KEY (tg_id) REFERENCES users(tg_id)
                    )
                """)
                
                # Reactions table
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS reactions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        drop_id INTEGER NOT NULL,
                        reacted_by_tg_id INTEGER NOT NULL,
                        reacted_by_tg_username TEXT,
                        emoji TEXT NOT NULL,
                        reacted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (drop_id) REFERENCES drops(id),
                        FOREIGN KEY (reacted_by_tg_id) REFERENCES users(tg_id)
                    )
                """)
                
                # Payments table
                await db.execute("""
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
                        metadata TEXT,
                        FOREIGN KEY (user_id) REFERENCES users(tg_id)
                    )
                """)
                
                # Bans table
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS bans (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        tg_id INTEGER NOT NULL,
                        tg_username TEXT,
                        x_username TEXT,
                        reason TEXT NOT NULL,
                        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        chat_id INTEGER,
                        ban_type TEXT DEFAULT 'temporary',
                        fine_amount REAL,
                        payment_id INTEGER,
                        expires_at TIMESTAMP,
                        FOREIGN KEY (tg_id) REFERENCES users(tg_id),
                        FOREIGN KEY (payment_id) REFERENCES payments(id)
                    )
                """)
                
                # Reputation table
                await db.execute("""
                    CREATE TABLE IF NOT EXISTS reputation (
                        tg_id INTEGER PRIMARY KEY,
                        score INTEGER DEFAULT 0,
                        last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (tg_id) REFERENCES users(tg_id)
                    )
                """)
                
                await db.commit()
                logger.info("Database initialized successfully")
                
        except Exception as e:
            logger.error(f"Error initializing database: {e}")
            raise
    
    # Group methods
    async def add_group(self, chat_id: int, title: str) -> None:
        """Add a new group."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "INSERT OR IGNORE INTO groups (chat_id, title) VALUES (?, ?)",
                    (chat_id, title)
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error adding group: {e}")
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
    
    async def update_group_settings(self, chat_id: int, settings: Dict[str, Any]) -> None:
        """Update group settings."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                # Build dynamic update query
                set_clauses = []
                values = []
                
                for key, value in settings.items():
                    set_clauses.append(f"{key} = ?")
                    values.append(value)
                
                values.append(chat_id)
                
                query = f"UPDATE groups SET {', '.join(set_clauses)} WHERE chat_id = ?"
                await db.execute(query, values)
                await db.commit()
        except Exception as e:
            logger.error(f"Error updating group settings: {e}")
            raise
    
    # Topic methods
    async def create_topic(self, topic_id: int, group_id: int, topic_name: str = "", 
                          mode: str = "session", approved: bool = False) -> None:
        """Create a new topic."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """INSERT OR REPLACE INTO topics 
                       (topic_id, group_id, topic_name, mode, approved) 
                       VALUES (?, ?, ?, ?, ?)""",
                    (topic_id, group_id, topic_name, mode, approved)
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
                    (topic_id, group_id)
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
                    (group_id,)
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
                    (mode, topic_id, group_id)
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
                    (approved, topic_id)
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error approving topic: {e}")
            raise
    
    async def set_signout_topic(self, group_id: int, topic_id: int) -> None:
        """Set signout topic for a group."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE groups SET signout_topic_id = ? WHERE chat_id = ?",
                    (topic_id, group_id)
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error setting signout topic: {e}")
            raise
    
    # User methods
    async def add_user(self, tg_id: int, tg_username: str = "", x_username: str = "") -> None:
        """Add a new user."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """INSERT OR REPLACE INTO users (tg_id, tg_username, x_username) 
                       VALUES (?, ?, ?)""",
                    (tg_id, tg_username, x_username)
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
                    (tg_id, x_username)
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
                    (tg_id,)
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting user drops: {e}")
            return []
    
    async def get_leaderboard(self, chat_id: int, limit: int = 10) -> List[Dict[str, Any]]:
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
                    (chat_id, limit)
                ) as cursor:
                    rows = await cursor.fetchall()
                    return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting leaderboard: {e}")
            return []
    
    # Statistics methods
    async def get_user_count(self, chat_id: int) -> int:
        """Get total user count for a chat."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(DISTINCT tg_id) FROM drops WHERE chat_id = ?", (chat_id,)
                ) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else 0
        except Exception as e:
            logger.error(f"Error getting user count: {e}")
            return 0
    
    async def get_active_sessions_count(self, chat_id: int) -> int:
        """Get active sessions count for a chat."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT COUNT(*) FROM sessions WHERE chat_id = ? AND active = TRUE", (chat_id,)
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
    
    # Session methods
    async def create_session(self, chat_id: int, chat_title: str, topic_id: int = None) -> int:
        """Create a new session."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                cursor = await db.execute(
                    """INSERT INTO sessions (chat_id, chat_title, topic_id) 
                       VALUES (?, ?, ?)""",
                    (chat_id, chat_title, topic_id)
                )
                session_id = cursor.lastrowid
                await db.commit()
                return session_id
        except Exception as e:
            logger.error(f"Error creating session: {e}")
            raise
    
    async def end_session(self, session_id: int) -> None:
        """End a session."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE sessions SET active = FALSE, end_time = CURRENT_TIMESTAMP WHERE id = ?",
                    (session_id,)
                )
                await db.commit()
        except Exception as e:
            logger.error(f"Error ending session: {e}")
            raise
    
    # Drop methods
    async def add_drop(self, session_id: int, chat_id: int, tg_id: int, 
                      tg_username: str, x_username: str, link: str, 
                      topic_id: int = None) -> int:
        """Add a new drop."""
        try:
            async with aiosqlite.connect(self.db_path) as db:
                cursor = await db.execute(
                    """INSERT INTO drops 
                       (session_id, chat_id, tg_id, tg_username, x_username, link, topic_id) 
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (session_id, chat_id, tg_id, tg_username, x_username, link, topic_id)
                )
                drop_id = cursor.lastrowid
                await db.commit()
                return drop_id
        except Exception as e:
            logger.error(f"Error adding drop: {e}")
            raise