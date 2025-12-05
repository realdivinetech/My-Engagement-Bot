"""
Reaction tracking service for N-links modes.
"""

import logging
import warnings
import aiosqlite
from typing import List, Dict, Optional, Any
from datetime import datetime, timezone
from ..database.db_manager import DatabaseManager


logger = logging.getLogger(__name__)


class ConfigurationError(Exception):
    pass


class ReactionService:
    """Manages reaction tracking for engagement validation."""

    def __init__(self, db: DatabaseManager):
        """
        Initialize reaction service.

        Args:
            db: Database manager instance
        """
        self.db = db
        # Validate and cache database path
        if (
            hasattr(self.db, "db_path")
            and isinstance(getattr(self.db, "db_path"), str)
            and getattr(self.db, "db_path")
        ):
            self._db_path = getattr(self.db, "db_path")
        elif (
            hasattr(self.db, "db_file")
            and isinstance(getattr(self.db, "db_file"), str)
            and getattr(self.db, "db_file")
        ):
            warnings.warn(
                "DatabaseManager.db_file is deprecated; use db_path instead",
                DeprecationWarning,
            )
            self._db_path = getattr(self.db, "db_file")
        else:
            raise ConfigurationError(
                "ReactionService configuration error: DatabaseManager must expose a non-empty 'db_path' (preferred) or 'db_file' string."
            )

    @property
    def db_path(self) -> str:
        """Return validated, cached database path."""
        return self._db_path

    async def record_reaction(
        self, drop_id: int, user_id: int, username: str, emoji: str
    ) -> bool:
        """
        Record a user's reaction to a drop.

        Args:
            drop_id: Drop ID
            user_id: User who reacted
            username: User's username
            emoji: Emoji used

        Returns:
            True if recorded successfully
        """
        try:
            now = datetime.now(timezone.utc).isoformat()
            async with aiosqlite.connect(self.db_path, timeout=30) as db:
                await db.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_reactions_unique ON reactions (drop_id, reacted_by_tg_id)"
                )
                await db.execute(
                    """
                    INSERT OR IGNORE INTO reactions 
                    (drop_id, reacted_by_tg_id, reacted_by_tg_username, emoji, reacted_at)
                    VALUES (?, ?, ?, ?, ?)
                """,
                    (drop_id, user_id, username, emoji, now),
                )
                await db.commit()
            logger.info(f"Recorded reaction from {user_id} to drop {drop_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to record reaction: {e}")
            return False

    async def count_user_reactions_since(
        self, user_id: int, topic_id: int, since_timestamp: Optional[str]
    ) -> int:
        """
        Count how many distinct drops a user has reacted to since a timestamp.

        Args:
            user_id: User ID
            topic_id: Topic ID
            since_timestamp: ISO timestamp or None

        Returns:
            Count of distinct drops reacted to
        """
        async with aiosqlite.connect(self.db_path, timeout=30) as db:
            if since_timestamp:
                cur = await db.execute(
                    """
                    SELECT COUNT(DISTINCT r.drop_id)
                    FROM reactions r
                    JOIN drops d ON r.drop_id = d.id
                    WHERE r.reacted_by_tg_id = ?
                      AND d.topic_id = ?
                      AND r.reacted_at > ?
                      AND d.tg_id != ?
                """,
                    (user_id, topic_id, since_timestamp, user_id),
                )
            else:
                cur = await db.execute(
                    """
                    SELECT COUNT(DISTINCT r.drop_id)
                    FROM reactions r
                    JOIN drops d ON r.drop_id = d.id
                    WHERE r.reacted_by_tg_id = ?
                      AND d.topic_id = ?
                      AND d.tg_id != ?
                """,
                    (user_id, topic_id, user_id),
                )

            row = await cur.fetchone()
            return row[0] if row else 0

    async def get_last_accepted_timestamp(
        self, user_id: int, topic_id: int
    ) -> Optional[str]:
        """
        Get timestamp of user's last accepted drop in a topic.

        Args:
            user_id: User ID
            topic_id: Topic ID

        Returns:
            ISO timestamp or None
        """
        async with aiosqlite.connect(self.db_path, timeout=30) as db:
            cur = await db.execute(
                """
                SELECT accepted_at
                FROM drops
                WHERE tg_id = ? AND topic_id = ? AND accepted = 1
                ORDER BY accepted_at DESC
                LIMIT 1
            """,
                (user_id, topic_id),
            )
            row = await cur.fetchone()
            return row[0] if row else None

    async def get_last_accepted_in_group(self, user_id: int, chat_id: int) -> Optional[str]:
        async with aiosqlite.connect(self.db_path, timeout=30) as db:
            cur = await db.execute(
                """
                SELECT MAX(accepted_at)
                FROM drops
                WHERE tg_id = ? AND chat_id = ? AND accepted = 1
                """,
                (user_id, chat_id),
            )
            row = await cur.fetchone()
            return row[0] if row and row[0] else None

    async def get_user_reaction_count(self, chat_id: int, user_id: int) -> int:
        last = await self.get_last_accepted_in_group(user_id, chat_id)
        async with aiosqlite.connect(self.db_path, timeout=30) as db:
            if last:
                cur = await db.execute(
                    """
                    SELECT COUNT(DISTINCT r.drop_id)
                    FROM reactions r
                    JOIN drops d ON r.drop_id = d.id
                    WHERE r.reacted_by_tg_id = ?
                      AND d.chat_id = ?
                      AND d.tg_id != ?
                      AND r.reacted_at > ?
                    """,
                    (user_id, chat_id, user_id, last),
                )
            else:
                cur = await db.execute(
                    """
                    SELECT COUNT(DISTINCT r.drop_id)
                    FROM reactions r
                    JOIN drops d ON r.drop_id = d.id
                    WHERE r.reacted_by_tg_id = ?
                      AND d.chat_id = ?
                      AND d.tg_id != ?
                    """,
                    (user_id, chat_id, user_id),
                )
            row = await cur.fetchone()
            return row[0] if row else 0

    async def reset_user_reactions(self, chat_id: int, user_id: int) -> None:
        last = await self.get_last_accepted_in_group(user_id, chat_id)
        if not last:
            return
        async with aiosqlite.connect(self.db_path, timeout=30) as db:
            await db.execute(
                """
                DELETE FROM reactions
                WHERE reacted_by_tg_id = ?
                  AND drop_id IN (SELECT id FROM drops WHERE chat_id = ?)
                  AND reacted_at <= ?
                """,
                (user_id, chat_id, last),
            )
            await db.commit()

    async def has_sufficient_reactions(
        self, user_id: int, topic_id: int, required: int
    ) -> bool:
        """
        Check if user has sufficient reactions to drop.

        Args:
            user_id: User ID
            topic_id: Topic ID
            required: Required reaction count

        Returns:
            True if user has enough reactions
        """
        last_accepted = await self.get_last_accepted_timestamp(user_id, topic_id)
        count = await self.count_user_reactions_since(user_id, topic_id, last_accepted)
        return count >= required

    async def get_reaction_count(self, drop_id: int) -> int:
        """
        Get total reaction count for a drop.

        Args:
            drop_id: Drop ID

        Returns:
            Reaction count
        """
        async with aiosqlite.connect(self.db_path, timeout=30) as db:
            cur = await db.execute(
                "SELECT COUNT(*) FROM reactions WHERE drop_id = ?", (drop_id,)
            )
            row = await cur.fetchone()
            return row[0] if row else 0

    async def get_reactors(self, drop_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        try:
            async with aiosqlite.connect(self.db_path, timeout=30) as db:
                db.row_factory = aiosqlite.Row
                cur = await db.execute(
                    """
                    SELECT reacted_by_tg_id, reacted_by_tg_username, emoji, reacted_at
                    FROM reactions
                    WHERE drop_id = ?
                    ORDER BY reacted_at ASC
                    LIMIT ?
                    """,
                    (drop_id, limit),
                )
                rows = await cur.fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Failed to list reactors: {e}")
            return []
