"""
Tests for session management functionality.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime

from bot.services.session_service import SessionService
from bot.database.db_manager import DatabaseManager


class TestSessionService:
    """Test cases for SessionService."""
    
    @pytest.fixture
    def mock_db_manager(self):
        """Create mock database manager."""
        db_manager = AsyncMock(spec=DatabaseManager)
        return db_manager
    
    @pytest.fixture
    def session_service(self, mock_db_manager):
        """Create SessionService instance with mock dependencies."""
        return SessionService(mock_db_manager)
    
    @pytest.mark.asyncio
    async def test_start_session_success(self, session_service, mock_db_manager):
        """Test successful session start."""
        # Arrange
        chat_id = -1001234567890
        admin_id = 123456789
        topic_id = None
        
        mock_db_manager.get_active_session.return_value = None
        mock_db_manager.add_session.return_value = 'session_123'
        
        # Act
        result = await session_service.start_session(chat_id, admin_id, topic_id)
        
        # Assert
        assert result is True
        mock_db_manager.get_active_session.assert_called_once_with(chat_id, topic_id)
        mock_db_manager.add_session.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_start_session_already_active(self, session_service, mock_db_manager):
        """Test starting session when one is already active."""
        # Arrange
        chat_id = -1001234567890
        admin_id = 123456789
        topic_id = None
        
        mock_db_manager.get_active_session.return_value = {
            'session_id': 'existing_session',
            'status': 'active'
        }
        
        # Act
        result = await session_service.start_session(chat_id, admin_id, topic_id)
        
        # Assert
        assert result is False
        mock_db_manager.add_session.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_end_session_success(self, session_service, mock_db_manager):
        """Test successful session end."""
        # Arrange
        chat_id = -1001234567890
        admin_id = 123456789
        topic_id = None
        
        mock_db_manager.get_active_session.return_value = {
            'session_id': 'active_session',
            'status': 'active'
        }
        mock_db_manager.end_session.return_value = True
        
        # Act
        result = await session_service.end_session(chat_id, admin_id, topic_id)
        
        # Assert
        assert result is True
        mock_db_manager.end_session.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_end_session_no_active_session(self, session_service, mock_db_manager):
        """Test ending session when none is active."""
        # Arrange
        chat_id = -1001234567890
        admin_id = 123456789
        topic_id = None
        
        mock_db_manager.get_active_session.return_value = None
        
        # Act
        result = await session_service.end_session(chat_id, admin_id, topic_id)
        
        # Assert
        assert result is False
        mock_db_manager.end_session.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_record_signout_success(self, session_service, mock_db_manager):
        """Test successful signout recording."""
        # Arrange
        chat_id = -1001234567890
        user_id = 987654321
        session_id = 'session_123'
        topic_id = None
        
        mock_db_manager.get_user_signout.return_value = None
        mock_db_manager.add_signout.return_value = True
        
        # Act
        result = await session_service.record_signout(chat_id, user_id, session_id, topic_id)
        
        # Assert
        assert result is True
        mock_db_manager.add_signout.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_record_signout_already_signed_out(self, session_service, mock_db_manager):
        """Test signout when user already signed out."""
        # Arrange
        chat_id = -1001234567890
        user_id = 987654321
        session_id = 'session_123'
        topic_id = None
        
        mock_db_manager.get_user_signout.return_value = {
            'user_id': user_id,
            'session_id': session_id
        }
        
        # Act
        result = await session_service.record_signout(chat_id, user_id, session_id, topic_id)
        
        # Assert
        assert result is False
        mock_db_manager.add_signout.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_get_session_defaulters(self, session_service, mock_db_manager):
        """Test getting session defaulters."""
        # Arrange
        chat_id = -1001234567890
        session_id = 'session_123'
        
        mock_drops = [
            {'user_id': 111, 'username': 'user1'},
            {'user_id': 222, 'username': 'user2'},
            {'user_id': 333, 'username': 'user3'}
        ]
        
        mock_signouts = [
            {'user_id': 111},  # user1 signed out
            {'user_id': 333}   # user3 signed out
        ]
        
        mock_db_manager.get_session_drops.return_value = mock_drops
        mock_db_manager.get_session_signouts.return_value = mock_signouts
        
        # Act
        defaulters = await session_service.get_session_defaulters(chat_id, session_id)
        
        # Assert
        assert len(defaulters) == 1
        assert defaulters[0]['user_id'] == 222
        assert defaulters[0]['username'] == 'user2'
    
    @pytest.mark.asyncio
    async def test_get_session_stats(self, session_service, mock_db_manager):
        """Test getting session statistics."""
        # Arrange
        chat_id = -1001234567890
        session_id = 'session_123'
        
        mock_db_manager.get_session_drops.return_value = [{'id': 1}, {'id': 2}, {'id': 3}]
        mock_db_manager.get_session_signouts.return_value = [{'id': 1}, {'id': 2}]
        
        # Act
        stats = await session_service.get_session_stats(chat_id, session_id)
        
        # Assert
        assert stats['total_drops'] == 3
        assert stats['total_signouts'] == 2
        assert stats['defaulters_count'] == 1


if __name__ == '__main__':
    pytest.main([__file__])