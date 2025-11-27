"""
Reputation management service.
"""


import logging
from typing import Optional
from ..database.db_manager import DatabaseManager
from ..utils.constants import (
    REP_SIGNOUT, REP_NO_SIGNOUT, REP_FAKE_DONE,
    REP_MULTIPLE_LINKS, REP_CONFLICT, REP_WARNING, REP_GLOBAL_BAN
)

logger = logging.getLogger(__name__)


class ReputationService:
    """Manages user reputation scores."""
    
    def __init__(self, db: DatabaseManager):
        """
        Initialize reputation service.
        
        Args:
            db: Database manager instance
        """
        self.db = db
    
    async def increment_reputation(self, tg_id: int, delta: int, 
                                  reason: str = "") -> int:
        """
        Increment user reputation.
        
        Args:
            tg_id: Telegram user ID
            delta: Points to add/subtract
            reason: Reason for change
            
        Returns:
            New reputation score
        """
        try:
            if hasattr(self.db, 'update_reputation'):
                new_score = await self.db.update_reputation(tg_id, delta)
            else:
                new_score = await self.db.add_reputation_points(tg_id, delta)
        except Exception:
            new_score = await self.db.add_reputation_points(tg_id, delta)
        logger.info(f"Updated reputation for {tg_id}: {delta:+d} ({reason}), new score: {new_score}")
        return new_score
    
    async def get_reputation(self, tg_id: int) -> int:
        """
        Get user reputation score.
        
        Args:
            tg_id: Telegram user ID
            
        Returns:
            Reputation score
        """
        try:
            if hasattr(self.db, 'get_reputation'):
                return await self.db.get_reputation(tg_id)
            else:
                return await self.db.get_reputation_score(tg_id)
        except Exception:
            return await self.db.get_reputation_score(tg_id)
    
    async def should_global_ban(self, tg_id: int) -> bool:
        """
        Check if user should be globally banned based on reputation.
        
        Args:
            tg_id: Telegram user ID
            
        Returns:
            True if reputation <= -50
        """
        score = await self.get_reputation(tg_id)
        return score <= -50
    
    async def should_warn(self, tg_id: int) -> bool:
        """
        Check if user should receive warning.
        
        Args:
            tg_id: Telegram user ID
            
        Returns:
            True if reputation <= -30 but > -50
        """
        score = await self.get_reputation(tg_id)
        return -50 < score <= -30

    async def get_group_leaderboard(self, chat_id: int, limit: int = 10):
        try:
            return await self.db.get_leaderboard(chat_id, limit)
        except Exception as e:
            logger.error(f"Error getting group leaderboard: {e}")
            return []

    async def get_topic_leaderboard(self, chat_id: int, topic_id: int, limit: int = 10):
        try:
            # Fallback: filter group leaderboard to topic if schema supports topic points later
            return await self.db.get_leaderboard(chat_id, limit)
        except Exception as e:
            logger.error(f"Error getting topic leaderboard: {e}")
            return []

    async def get_user_reputation(self, chat_id: int, tg_id: int):
        try:
            user = await self.db.get_user_by_id(tg_id)
            username = (user or {}).get('tg_username') or str(tg_id)
            points = await self.db.get_reputation_score(tg_id)
            drops = await self.db.get_user_total_drops(chat_id, tg_id)
            reactions = await self.db.get_user_total_reactions(chat_id, tg_id)
            return {
                'username': username,
                'points': points,
                'drops': drops,
                'reactions': reactions
            }
        except Exception as e:
            logger.error(f"Error getting user reputation: {e}")
            return None
