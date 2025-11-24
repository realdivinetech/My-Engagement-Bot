"""
Session management service.
"""

import random
import logging
from typing import Optional, Tuple, List
from datetime import datetime, timezone
from ..database.db_manager import DatabaseManager
from ..utils.constants import MODE_SESSION


logger = logging.getLogger(__name__)


class SessionService:
    """Manages engagement sessions."""
    
    def __init__(self, db: DatabaseManager):
        """
        Initialize session service.
        
        Args:
            db: Database manager instance
        """
        self.db = db
    
    async def start_session(self, chat_id: int, chat_title: str, 
                          topic_id: Optional[int] = None) -> int:
        """
        Start a new engagement session.
        
        Args:
            chat_id: Group chat ID
            chat_title: Group title
            topic_id: Optional topic ID for topic-specific sessions
            
        Returns:
            Session ID
        """
        # Generate unique session ID
        session_id = random.randint(10000000, 99999999)
        
        await self.db.create_session(session_id, chat_id, chat_title, topic_id)
        logger.info(f"Started session {session_id} in chat {chat_id}, topic {topic_id}")
        
        return session_id
    
    async def end_session(self, session_id: int, chat_id: int) -> None:
        """
        End an active session.
        
        Args:
            session_id: Session ID to end
            chat_id: Group chat ID
        """
        await self.db.end_session(session_id, chat_id)
        logger.info(f"Ended session {session_id} in chat {chat_id}")
    
    async def get_active_session(self, chat_id: int, 
                                topic_id: Optional[int] = None) -> Optional[int]:
        """
        Get active session ID for a chat/topic.
        
        Args:
            chat_id: Group chat ID
            topic_id: Optional topic ID
            
        Returns:
            Session ID or None
        """
        return await self.db.get_active_session(chat_id, topic_id)
    
    async def is_session_active(self, chat_id: int, 
                               topic_id: Optional[int] = None) -> bool:
        """
        Check if a session is active.
        
        Args:
            chat_id: Group chat ID
            topic_id: Optional topic ID
            
        Returns:
            True if session is active
        """
        session_id = await self.get_active_session(chat_id, topic_id)
        return session_id is not None