"""
Tests for reputation system functionality.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime

from bot.services.reputation_service import ReputationService
from bot.database.db_manager import DatabaseManager
from bot.utils.constants import REPUTATION_VALUES


class TestReputationService:
    """Test cases for ReputationService."""
    
    @pytest.fixture
    def mock_db_manager(self):
        """Create mock database manager."""
        return AsyncMock(spec=DatabaseManager)
    
    @pytest.fixture
    def reputation_service(self, mock_db_manager):
        """Create ReputationService instance with mock dependencies."""
        return ReputationService(mock_db_manager)
    
    @pytest.mark.asyncio
    async def test_update_reputation_drop_accepted(self, reputation_service, mock_db_manager):
        """Test reputation update for accepted drop."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        action = 'drop_accepted'
        
        mock_db_manager.get_user_reputation.return_value = {'points': 100}
        mock_db_manager.update_user_reputation.return_value = True
        
        # Act
        result = await reputation_service.update_reputation(chat_id, user_id, action)
        
        # Assert
        assert result is True
        expected_points = 100 + REPUTATION_VALUES[action]
        mock_db_manager.update_user_reputation.assert_called_once()
        
        # Check that the correct points were calculated
        call_args = mock_db_manager.update_user_reputation.call_args[0]
        assert call_args[2] == expected_points
    
    @pytest.mark.asyncio
    async def test_update_reputation_new_user(self, reputation_service, mock_db_manager):
        """Test reputation update for new user."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        action = 'engagement_quality'
        
        mock_db_manager.get_user_reputation.return_value = None
        mock_db_manager.update_user_reputation.return_value = True
        
        # Act
        result = await reputation_service.update_reputation(chat_id, user_id, action)
        
        # Assert
        assert result is True
        expected_points = REPUTATION_VALUES[action]  # Starting from 0
        
        call_args = mock_db_manager.update_user_reputation.call_args[0]
        assert call_args[2] == expected_points
    
    @pytest.mark.asyncio
    async def test_update_reputation_violation(self, reputation_service, mock_db_manager):
        """Test reputation update for violation (negative points)."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        action = 'fake_engagement'
        
        mock_db_manager.get_user_reputation.return_value = {'points': 50}
        mock_db_manager.update_user_reputation.return_value = True
        
        # Act
        result = await reputation_service.update_reputation(chat_id, user_id, action)
        
        # Assert
        assert result is True
        expected_points = 50 + REPUTATION_VALUES[action]  # Should be negative
        
        call_args = mock_db_manager.update_user_reputation.call_args[0]
        assert call_args[2] == expected_points
    
    @pytest.mark.asyncio
    async def test_get_user_reputation(self, reputation_service, mock_db_manager):
        """Test getting user reputation."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        
        mock_reputation_data = {
            'user_id': user_id,
            'points': 150,
            'drops_count': 10,
            'signouts_count': 8,
            'violations_count': 1,
            'last_activity': '2024-01-01T10:00:00'
        }
        
        mock_db_manager.get_user_reputation.return_value = mock_reputation_data
        
        # Act
        reputation = await reputation_service.get_user_reputation(chat_id, user_id)
        
        # Assert
        assert reputation == mock_reputation_data
        mock_db_manager.get_user_reputation.assert_called_once_with(chat_id, user_id)
    
    @pytest.mark.asyncio
    async def test_get_group_leaderboard(self, reputation_service, mock_db_manager):
        """Test getting group leaderboard."""
        # Arrange
        chat_id = -1001234567890
        limit = 10
        
        mock_leaderboard = [
            {'user_id': 111, 'points': 200, 'username': 'user1'},
            {'user_id': 222, 'points': 150, 'username': 'user2'},
            {'user_id': 333, 'points': 100, 'username': 'user3'}
        ]
        
        mock_db_manager.get_group_leaderboard.return_value = mock_leaderboard
        
        # Act
        leaderboard = await reputation_service.get_group_leaderboard(chat_id, limit)
        
        # Assert
        assert len(leaderboard) == 3
        assert leaderboard[0]['points'] == 200  # Highest first
        mock_db_manager.get_group_leaderboard.assert_called_once_with(chat_id, limit)
    
    @pytest.mark.asyncio
    async def test_get_topic_leaderboard(self, reputation_service, mock_db_manager):
        """Test getting topic-specific leaderboard."""
        # Arrange
        chat_id = -1001234567890
        topic_id = 12345
        limit = 10
        
        mock_leaderboard = [
            {'user_id': 111, 'points': 80, 'username': 'user1'},
            {'user_id': 222, 'points': 60, 'username': 'user2'}
        ]
        
        mock_db_manager.get_topic_leaderboard.return_value = mock_leaderboard
        
        # Act
        leaderboard = await reputation_service.get_topic_leaderboard(chat_id, topic_id, limit)
        
        # Assert
        assert len(leaderboard) == 2
        mock_db_manager.get_topic_leaderboard.assert_called_once_with(chat_id, topic_id, limit)
    
    @pytest.mark.asyncio
    async def test_calculate_user_rank(self, reputation_service, mock_db_manager):
        """Test calculating user rank in group."""
        # Arrange
        chat_id = -1001234567890
        user_id = 222
        
        mock_db_manager.get_user_rank.return_value = 5
        
        # Act
        rank = await reputation_service.calculate_user_rank(chat_id, user_id)
        
        # Assert
        assert rank == 5
        mock_db_manager.get_user_rank.assert_called_once_with(chat_id, user_id)
    
    @pytest.mark.asyncio
    async def test_get_reputation_history(self, reputation_service, mock_db_manager):
        """Test getting user reputation history."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        limit = 20
        
        mock_history = [
            {
                'action': 'drop_accepted',
                'points_change': 10,
                'created_at': '2024-01-01T10:00:00',
                'details': 'Drop accepted in session'
            },
            {
                'action': 'engagement_quality',
                'points_change': 5,
                'created_at': '2024-01-01T09:30:00',
                'details': 'Quality engagement detected'
            }
        ]
        
        mock_db_manager.get_user_reputation_history.return_value = mock_history
        
        # Act
        history = await reputation_service.get_reputation_history(chat_id, user_id, limit)
        
        # Assert
        assert len(history) == 2
        assert history[0]['action'] == 'drop_accepted'
        mock_db_manager.get_user_reputation_history.assert_called_once_with(chat_id, user_id, limit)
    
    @pytest.mark.asyncio
    async def test_reset_user_reputation(self, reputation_service, mock_db_manager):
        """Test resetting user reputation."""
        # Arrange
        chat_id = -1001234567890
        user_id = 123456789
        admin_id = 987654321
        
        mock_db_manager.reset_user_reputation.return_value = True
        
        # Act
        result = await reputation_service.reset_user_reputation(chat_id, user_id, admin_id)
        
        # Assert
        assert result is True
        mock_db_manager.reset_user_reputation.assert_called_once_with(chat_id, user_id, admin_id)


if __name__ == '__main__':
    pytest.main([__file__])