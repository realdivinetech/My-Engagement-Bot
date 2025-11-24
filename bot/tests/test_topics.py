"""
Tests for topic management functionality.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime

from bot.services.topic_service import TopicService
from bot.database.db_manager import DatabaseManager
from bot.utils.constants import SESSION_MODE, REACTION_20_MODE, REACTION_30_MODE, PAID_MODE


class TestTopicService:
    """Test cases for TopicService."""
    
    @pytest.fixture
    def mock_db_manager(self):
        """Create mock database manager."""
        return AsyncMock(spec=DatabaseManager)
    
    @pytest.fixture
    def topic_service(self, mock_db_manager):
        """Create TopicService instance with mock dependencies."""
        return TopicService(mock_db_manager)
    
    @pytest.mark.asyncio
    async def test_set_topic_mode_success(self, topic_service, mock_db_manager):
        """Test successful topic mode setting."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        mode = SESSION_MODE
        
        mock_db_manager.get_topic.return_value = None
        mock_db_manager.add_topic.return_value = True
        
        # Act
        result = await topic_service.set_topic_mode(chat_id, topic_id, mode)
        
        # Assert
        assert result is True
        mock_db_manager.add_topic.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_set_topic_mode_update_existing(self, topic_service, mock_db_manager):
        """Test updating existing topic mode."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        mode = REACTION_20_MODE
        
        mock_existing_topic = {
            'topic_id': topic_id,
            'mode': SESSION_MODE,
            'approved': True
        }
        
        mock_db_manager.get_topic.return_value = mock_existing_topic
        mock_db_manager.update_topic.return_value = True
        
        # Act
        result = await topic_service.set_topic_mode(chat_id, topic_id, mode)
        
        # Assert
        assert result is True
        mock_db_manager.update_topic.assert_called_once()
        mock_db_manager.add_topic.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_approve_topic_success(self, topic_service, mock_db_manager):
        """Test successful topic approval."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        admin_id = 987654321
        
        mock_topic = {
            'topic_id': topic_id,
            'approved': False
        }
        
        mock_db_manager.get_topic.return_value = mock_topic
        mock_db_manager.update_topic.return_value = True
        
        # Act
        result = await topic_service.approve_topic(chat_id, topic_id, admin_id)
        
        # Assert
        assert result is True
        mock_db_manager.update_topic.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_approve_topic_not_found(self, topic_service, mock_db_manager):
        """Test approving non-existent topic."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        admin_id = 987654321
        
        mock_db_manager.get_topic.return_value = None
        
        # Act
        result = await topic_service.approve_topic(chat_id, topic_id, admin_id)
        
        # Assert
        assert result is False
        mock_db_manager.update_topic.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_set_signout_topic_success(self, topic_service, mock_db_manager):
        """Test setting signout topic for session mode."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        signout_topic_id = 67890
        
        mock_topic = {
            'topic_id': topic_id,
            'mode': SESSION_MODE,
            'approved': True
        }
        
        mock_db_manager.get_topic.return_value = mock_topic
        mock_db_manager.update_topic.return_value = True
        
        # Act
        result = await topic_service.set_signout_topic(chat_id, topic_id, signout_topic_id)
        
        # Assert
        assert result is True
        mock_db_manager.update_topic.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_set_signout_topic_wrong_mode(self, topic_service, mock_db_manager):
        """Test setting signout topic for non-session mode."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        signout_topic_id = 67890
        
        mock_topic = {
            'topic_id': topic_id,
            'mode': REACTION_20_MODE,  # Not session mode
            'approved': True
        }
        
        mock_db_manager.get_topic.return_value = mock_topic
        
        # Act
        result = await topic_service.set_signout_topic(chat_id, topic_id, signout_topic_id)
        
        # Assert
        assert result is False
        mock_db_manager.update_topic.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_get_topic_configuration(self, topic_service, mock_db_manager):
        """Test getting topic configuration."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        
        mock_topic = {
            'topic_id': topic_id,
            'mode': SESSION_MODE,
            'approved': True,
            'signout_topic_id': 67890,
            'created_at': '2024-01-01T10:00:00'
        }
        
        mock_db_manager.get_topic.return_value = mock_topic
        
        # Act
        config = await topic_service.get_topic_configuration(chat_id, topic_id)
        
        # Assert
        assert config == mock_topic
        mock_db_manager.get_topic.assert_called_once_with(chat_id, topic_id)
    
    @pytest.mark.asyncio
    async def test_remove_topic_success(self, topic_service, mock_db_manager):
        """Test successful topic removal."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        admin_id = 987654321
        
        mock_db_manager.remove_topic.return_value = True
        
        # Act
        result = await topic_service.remove_topic(chat_id, topic_id, admin_id)
        
        # Assert
        assert result is True
        mock_db_manager.remove_topic.assert_called_once_with(chat_id, topic_id)
    
    @pytest.mark.asyncio
    async def test_get_group_topics(self, topic_service, mock_db_manager):
        """Test getting all topics for a group."""
        # Arrange
        chat_id = -1001234567890
        
        mock_topics = [
            {
                'topic_id': 12345,
                'mode': SESSION_MODE,
                'approved': True,
                'name': 'General Session'
            },
            {
                'topic_id': 67890,
                'mode': REACTION_20_MODE,
                'approved': True,
                'name': '20 Reactions'
            }
        ]
        
        mock_db_manager.get_group_topics.return_value = mock_topics
        
        # Act
        topics = await topic_service.get_group_topics(chat_id)
        
        # Assert
        assert len(topics) == 2
        assert topics[0]['mode'] == SESSION_MODE
        assert topics[1]['mode'] == REACTION_20_MODE
        mock_db_manager.get_group_topics.assert_called_once_with(chat_id)
    
    @pytest.mark.asyncio
    async def test_is_topic_approved(self, topic_service, mock_db_manager):
        """Test checking if topic is approved."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        
        mock_topic = {
            'topic_id': topic_id,
            'approved': True
        }
        
        mock_db_manager.get_topic.return_value = mock_topic
        
        # Act
        is_approved = await topic_service.is_topic_approved(chat_id, topic_id)
        
        # Assert
        assert is_approved is True
        mock_db_manager.get_topic.assert_called_once_with(chat_id, topic_id)
    
    @pytest.mark.asyncio
    async def test_is_topic_approved_not_found(self, topic_service, mock_db_manager):
        """Test checking approval for non-existent topic."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        
        mock_db_manager.get_topic.return_value = None
        
        # Act
        is_approved = await topic_service.is_topic_approved(chat_id, topic_id)
        
        # Assert
        assert is_approved is False
        mock_db_manager.get_topic.assert_called_once_with(chat_id, topic_id)
    
    @pytest.mark.asyncio
    async def test_get_topic_statistics(self, topic_service, mock_db_manager):
        """Test getting topic statistics."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        
        mock_stats = {
            'total_drops': 25,
            'active_users': 8,
            'total_reactions': 150,
            'average_engagement': 6.0
        }
        
        mock_db_manager.get_topic_statistics.return_value = mock_stats
        
        # Act
        stats = await topic_service.get_topic_statistics(chat_id, topic_id)
        
        # Assert
        assert stats == mock_stats
        mock_db_manager.get_topic_statistics.assert_called_once_with(chat_id, topic_id)


if __name__ == '__main__':
    pytest.main([__file__])