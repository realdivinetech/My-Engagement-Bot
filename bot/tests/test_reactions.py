"""
Tests for reaction tracking functionality.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime

from bot.services.reaction_service import ReactionService
from bot.database.db_manager import DatabaseManager


class TestReactionService:
    """Test cases for ReactionService."""
    
    @pytest.fixture
    def mock_db_manager(self):
        """Create mock database manager."""
        return AsyncMock(spec=DatabaseManager)
    
    @pytest.fixture
    def reaction_service(self, mock_db_manager):
        """Create ReactionService instance with mock dependencies."""
        return ReactionService(mock_db_manager)
    
    @pytest.mark.asyncio
    async def test_add_reaction_success(self, reaction_service, mock_db_manager):
        """Test successful reaction addition."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        message_id = 987654321
        emoji = '👍'
        topic_id = None
        
        mock_db_manager.get_reaction.return_value = None
        mock_db_manager.add_reaction.return_value = True
        
        # Act
        result = await reaction_service.add_reaction(
            chat_id, user_id, message_id, emoji, topic_id
        )
        
        # Assert
        assert result is True
        mock_db_manager.add_reaction.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_add_reaction_duplicate(self, reaction_service, mock_db_manager):
        """Test adding duplicate reaction."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        message_id = 987654321
        emoji = '👍'
        topic_id = None
        
        mock_db_manager.get_reaction.return_value = {
            'user_id': user_id,
            'message_id': message_id,
            'emoji': emoji
        }
        
        # Act
        result = await reaction_service.add_reaction(
            chat_id, user_id, message_id, emoji, topic_id
        )
        
        # Assert
        assert result is False
        mock_db_manager.add_reaction.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_get_user_reaction_count(self, reaction_service, mock_db_manager):
        """Test getting user reaction count."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        topic_id = None
        
        mock_reactions = [
            {'id': 1, 'emoji': '👍'},
            {'id': 2, 'emoji': '❤️'},
            {'id': 3, 'emoji': '🔥'}
        ]
        
        mock_db_manager.get_user_reactions_since_last_drop.return_value = mock_reactions
        
        # Act
        count = await reaction_service.get_user_reaction_count(chat_id, user_id, topic_id)
        
        # Assert
        assert count == 3
        mock_db_manager.get_user_reactions_since_last_drop.assert_called_once_with(
            chat_id, user_id, topic_id
        )
    
    @pytest.mark.asyncio
    async def test_reset_user_reactions(self, reaction_service, mock_db_manager):
        """Test resetting user reactions."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        topic_id = None
        
        mock_db_manager.mark_reactions_as_counted.return_value = True
        
        # Act
        result = await reaction_service.reset_user_reactions(chat_id, user_id, topic_id)
        
        # Assert
        assert result is True
        mock_db_manager.mark_reactions_as_counted.assert_called_once_with(
            chat_id, user_id, topic_id
        )
    
    @pytest.mark.asyncio
    async def test_get_message_reactions(self, reaction_service, mock_db_manager):
        """Test getting reactions for a message."""
        # Arrange
        chat_id = -1001234567890
        message_id = 987654321
        
        mock_reactions = [
            {'user_id': 111, 'emoji': '👍', 'created_at': '2024-01-01T10:00:00'},
            {'user_id': 222, 'emoji': '❤️', 'created_at': '2024-01-01T10:01:00'},
            {'user_id': 333, 'emoji': '🔥', 'created_at': '2024-01-01T10:02:00'}
        ]
        
        mock_db_manager.get_message_reactions.return_value = mock_reactions
        
        # Act
        reactions = await reaction_service.get_message_reactions(chat_id, message_id)
        
        # Assert
        assert len(reactions) == 3
        assert reactions[0]['emoji'] == '👍'
        mock_db_manager.get_message_reactions.assert_called_once_with(chat_id, message_id)
    
    @pytest.mark.asyncio
    async def test_validate_reaction_quality_success(self, reaction_service, mock_db_manager):
        """Test reaction quality validation - success."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        
        # Mock recent reactions with good timing
        mock_recent_reactions = [
            {'created_at': '2024-01-01T10:00:00'},
            {'created_at': '2024-01-01T09:55:00'},
            {'created_at': '2024-01-01T09:50:00'}
        ]
        
        mock_db_manager.get_user_recent_reactions.return_value = mock_recent_reactions
        
        # Act
        is_valid = await reaction_service.validate_reaction_quality(chat_id, user_id)
        
        # Assert
        assert is_valid is True
    
    @pytest.mark.asyncio
    async def test_validate_reaction_quality_spam(self, reaction_service, mock_db_manager):
        """Test reaction quality validation - spam detected."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        
        # Mock rapid reactions (spam)
        base_time = datetime.now()
        mock_recent_reactions = [
            {'created_at': base_time.isoformat()},
            {'created_at': (base_time).isoformat()},
            {'created_at': (base_time).isoformat()},
            {'created_at': (base_time).isoformat()},
            {'created_at': (base_time).isoformat()}
        ]
        
        mock_db_manager.get_user_recent_reactions.return_value = mock_recent_reactions
        
        # Act
        is_valid = await reaction_service.validate_reaction_quality(chat_id, user_id)
        
        # Assert
        assert is_valid is False


if __name__ == '__main__':
    pytest.main([__file__])