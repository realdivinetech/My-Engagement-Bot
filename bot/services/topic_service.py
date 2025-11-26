"""
Topic management service.
"""


import logging
from typing import Optional, Dict, List
from ..database.db_manager import DatabaseManager
from ..utils.constants import MODE_SESSION, MODE_LINKS_20, MODE_LINKS_30

logger = logging.getLogger(__name__)


class TopicService:
    """Manages topics and their configurations."""
    
    def __init__(self, db: DatabaseManager):
        """
        Initialize topic service.
        
        Args:
            db: Database manager instance
        """
        self.db = db
    
    async def register_topic(self, topic_id: int, group_id: int, 
                           topic_name: str = "", auto_approve: bool = False) -> None:
        """
        Register a new topic.
        
        Args:
            topic_id: Topic/thread ID
            group_id: Parent group ID
            topic_name: Topic name
            auto_approve: Whether to auto-approve
        """
        await self.db.create_topic(topic_id, group_id, topic_name, 
                                  mode=MODE_SESSION, approved=auto_approve)
        logger.info(f"Registered topic {topic_id} in group {group_id}")
    
    async def get_topic(self, topic_id: int, group_id: int) -> Optional[Dict]:
        """
        Get topic configuration.
        
        Args:
            topic_id: Topic ID
            group_id: Group ID
            
        Returns:
            Topic dict or None
        """
        return await self.db.get_topic(topic_id, group_id)
    
    async def is_topic_approved(self, topic_id: int, group_id: int) -> bool:
        """
        Check if topic is approved.
        
        Args:
            topic_id: Topic ID
            group_id: Group ID
            
        Returns:
            True if approved
        """
        topic = await self.get_topic(topic_id, group_id)
        return bool(topic and topic.get("approved", False))
    
    async def set_topic_mode(self, topic_id: int, group_id: int, mode: str) -> None:
        """
        Set topic operating mode.
        
        Args:
            topic_id: Topic ID
            group_id: Group ID
            mode: Mode string (session, links:20, links:30, etc.)
        """
        await self.db.update_topic_mode(topic_id, group_id, mode)
        logger.info(f"Set topic {topic_id} mode to {mode}")
    
    async def approve_topic(self, topic_id: int, approved: bool = True) -> None:
        """
        Approve or unapprove a topic.
        
        Args:
            topic_id: Topic ID
            approved: Approval status
        """
        await self.db.approve_topic(topic_id, approved)
        logger.info(f"Topic {topic_id} approval set to {approved}")
    
    def parse_links_mode(self, mode: str) -> Optional[int]:
        """
        Parse links mode to get required reaction count.
        
        Args:
            mode: Mode string (e.g., "links:20")
            
        Returns:
            Required reaction count or None
        """
        if "links:" in mode:
            try:
                return int(mode.split(":")[1])
            except:
                pass
        return None
