"""
Database manager for all database operations.
"""


import aiosqlite
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
from .models import (
    Group, Topic, Session, Drop, Reaction, Payment, 
    Ban, Reputation, GroupSettings
)

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manages all database operations."""
    
    def __init__(self, db_file: str):
        """
        Initialize database manager.
        
        Args:
            db_file: Path to SQLite database file
        """
        self.db_file = db_file
    
    async def init_db(self):
        """Initialize database schema."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            await db.execute("PRAGMA journal_mode=DELETE;")
            
            await db.executescript("""
                -- Groups
                CREATE TABLE IF NOT EXISTS groups (
                    chat_id INTEGER PRIMARY KEY,
                    title TEXT,
                    joined_at TEXT,
                    approved INTEGER DEFAULT 0
                );
                
                -- Topics
                CREATE TABLE IF NOT EXISTS topics (
                    topic_id INTEGER PRIMARY KEY,
                    group_id INTEGER NOT NULL,
                    topic_name TEXT,
                    mode TEXT DEFAULT 'session',
                    approved INTEGER DEFAULT 0,
                    signout_topic_id INTEGER,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (group_id) REFERENCES groups(chat_id)
                );
                
                CREATE INDEX IF NOT EXISTS idx_topics_group ON topics(group_id);
                
                -- Sessions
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
                    start_message_id INTEGER,
                    topic_id INTEGER
                );
                
                -- Drops
                CREATE TABLE IF NOT EXISTS drops (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER,
                    chat_id INTEGER,
                    tg_id INTEGER,
                    tg_username TEXT,
                    x_username TEXT,
                    link TEXT,
                    timestamp TEXT,
                    message_id INTEGER,
                    topic_id INTEGER,
                    bot_message_id INTEGER,
                    accepted INTEGER DEFAULT 0,
                    accepted_at TEXT
                );
                
                CREATE INDEX IF NOT EXISTS idx_drops_session ON drops(session_id);
                CREATE INDEX IF NOT EXISTS idx_drops_user ON drops(tg_id);
                CREATE INDEX IF NOT EXISTS idx_drops_topic ON drops(topic_id);
                
                -- Reactions
                CREATE TABLE IF NOT EXISTS reactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    drop_id INTEGER NOT NULL,
                    reacted_by_tg_id INTEGER NOT NULL,
                    reacted_by_tg_username TEXT,
                    emoji TEXT,
                    reacted_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(drop_id, reacted_by_tg_id),
                    FOREIGN KEY (drop_id) REFERENCES drops(id)
                );
                
                CREATE INDEX IF NOT EXISTS idx_reactions_drop ON reactions(drop_id);
                CREATE INDEX IF NOT EXISTS idx_reactions_user ON reactions(reacted_by_tg_id);
                
                -- Payments
                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    amount REAL NOT NULL,
                    currency TEXT DEFAULT 'USD',
                    gateway TEXT NOT NULL,
                    invoice_id TEXT UNIQUE,
                    status TEXT DEFAULT 'pending',
                    purpose TEXT,
                    chat_id INTEGER,
                    session_id INTEGER,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    completed_at TEXT,
                    metadata TEXT
                );
                
                CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id);
                CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status);
                CREATE INDEX IF NOT EXISTS idx_payments_invoice ON payments(invoice_id);
                
                -- Bans
                CREATE TABLE IF NOT EXISTS bans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tg_id INTEGER,
                    tg_username TEXT,
                    x_username TEXT,
                    reason TEXT,
                    timestamp TEXT,
                    chat_id INTEGER,
                    ban_type TEXT DEFAULT 'permanent',
                    fine_amount REAL,
                    payment_id INTEGER,
                    expires_at TEXT,
                    FOREIGN KEY (payment_id) REFERENCES payments(id)
                );
                
                CREATE INDEX IF NOT EXISTS idx_bans_user ON bans(tg_id);
                CREATE INDEX IF NOT EXISTS idx_bans_chat ON bans(chat_id);
                
                -- Reputation
                CREATE TABLE IF NOT EXISTS reputation (
                    tg_id INTEGER PRIMARY KEY,
                    score INTEGER DEFAULT 0,
                    last_updated TEXT DEFAULT CURRENT_TIMESTAMP
                );
                
                -- XID Mapping
                CREATE TABLE IF NOT EXISTS xid_map (
                    tg_id INTEGER PRIMARY KEY,
                    tg_username TEXT,
                    x_username TEXT,
                    pending_x TEXT
                );
                
                -- Done (signouts)
                CREATE TABLE IF NOT EXISTS done (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER,
                    chat_id INTEGER,
                    tg_id INTEGER,
                    tg_username TEXT,
                    timestamp TEXT,
                    UNIQUE (session_id, chat_id, tg_id)
                );
                
                -- Group Settings
                CREATE TABLE IF NOT EXISTS group_settings (
                    chat_id INTEGER PRIMARY KEY,
                    reminder_interval INTEGER DEFAULT 10,
                    media_only INTEGER DEFAULT 0,
                    default_mode TEXT DEFAULT 'session',
                    fine_amount REAL DEFAULT 10.0,
                    paid_drop_price REAL DEFAULT 6.0
                );
                
                -- Session Messages (for cleanup)
                CREATE TABLE IF NOT EXISTS session_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER,
                    chat_id INTEGER,
                    message_id INTEGER
                );
                
                -- Temporary Bans
                CREATE TABLE IF NOT EXISTS temp_bans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER,
                    tg_id INTEGER,
                    unban_time TEXT,
                    reason TEXT,
                    penalty INTEGER DEFAULT -10
                );
                
                -- Defaulter Bans
                CREATE TABLE IF NOT EXISTS defaulter_bans (
                    chat_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    until_date TIMESTAMP NOT NULL,
                    restricted BOOLEAN DEFAULT FALSE,
                    reason TEXT,
                    PRIMARY KEY (chat_id, user_id)
                );
                
                -- Pending Messages
                CREATE TABLE IF NOT EXISTS pending_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    text TEXT,
                    parse_mode TEXT,
                    group_id INTEGER,
                    timestamp TEXT
                );
                
                -- Allowed Groups
                CREATE TABLE IF NOT EXISTS allowed_groups (
                    chat_id INTEGER PRIMARY KEY,
                    title TEXT,
                    approved INTEGER DEFAULT 0,
                    added_by INTEGER,
                    added_at TEXT
                );
            """)
            
            await db.commit()
            logger.info("Database initialized successfully")
    
    # Group operations
    async def register_group(self, chat_id: int, title: str, approved: bool = False) -> None:
        """Register a new group."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            await db.execute(
                "INSERT OR REPLACE INTO groups (chat_id, title, joined_at, approved) VALUES (?, ?, ?, ?)",
                (chat_id, title, now, int(approved))
            )
            await db.commit()
    
    async def is_group_approved(self, chat_id: int) -> bool:
        """Check if a group is approved."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            cur = await db.execute(
                "SELECT approved FROM groups WHERE chat_id=?",
                (chat_id,)
            )
            row = await cur.fetchone()
            return bool(row and row[0])
    
    # Topic operations
    async def create_topic(self, topic_id: int, group_id: int, topic_name: str, 
                          mode: str = "session", approved: bool = False) -> None:
        """Create a new topic."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            await db.execute("""
                INSERT OR REPLACE INTO topics 
                (topic_id, group_id, topic_name, mode, approved)
                VALUES (?, ?, ?, ?, ?)
            """, (topic_id, group_id, topic_name, mode, int(approved)))
            await db.commit()
    
    async def get_topic(self, topic_id: int, group_id: int) -> Optional[Dict]:
        """Get topic details."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            cur = await db.execute("""
                SELECT topic_id, group_id, topic_name, mode, approved, signout_topic_id, created_at
                FROM topics WHERE topic_id=? AND group_id=?
            """, (topic_id, group_id))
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
                "created_at": row[6]
            }
    
    async def update_topic_mode(self, topic_id: int, group_id: int, mode: str) -> None:
        """Update topic mode."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            await db.execute(
                "UPDATE topics SET mode=? WHERE topic_id=? AND group_id=?",
                (mode, topic_id, group_id)
            )
            await db.commit()
    
    async def approve_topic(self, topic_id: int, approved: bool = True) -> None:
        """Approve or unapprove a topic."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            await db.execute(
                "UPDATE topics SET approved=? WHERE topic_id=?",
                (int(approved), topic_id)
            )
            await db.commit()
    
    # Session operations
    async def create_session(self, session_id: int, chat_id: int, chat_title: str,
                           topic_id: Optional[int] = None) -> None:
        """Create a new session."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            await db.execute("""
                INSERT INTO sessions 
                (id, chat_id, chat_title, start_time, active, topic_id)
                VALUES (?, ?, ?, ?, 1, ?)
            """, (session_id, chat_id, chat_title, now, topic_id))
            await db.commit()
    
    async def get_active_session(self, chat_id: int, topic_id: Optional[int] = None) -> Optional[int]:
        """Get active session ID."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            if topic_id:
                cur = await db.execute(
                    "SELECT id FROM sessions WHERE active=1 AND chat_id=? AND topic_id=? ORDER BY id DESC LIMIT 1",
                    (chat_id, topic_id)
                )
            else:
                cur = await db.execute(
                    "SELECT id FROM sessions WHERE active=1 AND chat_id=? AND topic_id IS NULL ORDER BY id DESC LIMIT 1",
                    (chat_id,)
                )
            row = await cur.fetchone()
            return row[0] if row else None
    
    async def end_session(self, session_id: int, chat_id: int) -> None:
        """End a session."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            await db.execute(
                "UPDATE sessions SET end_time=?, active=0 WHERE id=? AND chat_id=?",
                (now, session_id, chat_id)
            )
            await db.commit()
    
    # Payment operations
    async def create_payment(self, user_id: int, amount: float, gateway: str,
                           invoice_id: str, purpose: str, chat_id: Optional[int] = None) -> int:
        """Create a payment record."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            cur = await db.execute("""
                INSERT INTO payments 
                (user_id, amount, gateway, invoice_id, status, purpose, chat_id, created_at)
                VALUES (?, ?, ?, ?, 'pending', ?, ?, ?)
            """, (user_id, amount, gateway, invoice_id, purpose, chat_id, now))
            await db.commit()
            return cur.lastrowid
    
    async def update_payment_status(self, invoice_id: str, status: str) -> None:
        """Update payment status."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            await db.execute(
                "UPDATE payments SET status=?, completed_at=? WHERE invoice_id=?",
                (status, now if status == 'completed' else None, invoice_id)
            )
            await db.commit()
    
    async def get_pending_payments(self, user_id: int) -> List[Dict]:
        """Get user's pending payments."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            cur = await db.execute("""
                SELECT id, amount, gateway, invoice_id, purpose, created_at
                FROM payments
                WHERE user_id=? AND status='pending'
                ORDER BY created_at DESC
            """, (user_id,))
            rows = await cur.fetchall()
            return [
                {
                    "id": r[0],
                    "amount": r[1],
                    "gateway": r[2],
                    "invoice_id": r[3],
                    "purpose": r[4],
                    "created_at": r[5]
                }
                for r in rows
            ]
    
    # Reputation operations
    async def update_reputation(self, tg_id: int, delta: int) -> int:
        """Update user reputation."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            cur = await db.execute("SELECT score FROM reputation WHERE tg_id=?", (tg_id,))
            row = await cur.fetchone()
            
            if row:
                new_score = row[0] + delta
                await db.execute(
                    "UPDATE reputation SET score=?, last_updated=? WHERE tg_id=?",
                    (new_score, now, tg_id)
                )
            else:
                new_score = delta
                await db.execute(
                    "INSERT INTO reputation (tg_id, score, last_updated) VALUES (?, ?, ?)",
                    (tg_id, new_score, now)
                )
            
            await db.commit()
            return new_score
    
    async def get_reputation(self, tg_id: int) -> int:
        """Get user reputation score."""
        async with aiosqlite.connect(self.db_file, timeout=30) as db:
            cur = await db.execute("SELECT score FROM reputation WHERE tg_id=?", (tg_id,))
            row = await cur.fetchone()
            return row[0] if row else 0