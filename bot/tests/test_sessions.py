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
        chat_id = -1001234567890
        chat_title = "Test Group"
        topic_id = None
        mock_db_manager.create_session.return_value = 123
        result = await session_service.start_session(chat_id, chat_title, topic_id)
        assert result == 123
        mock_db_manager.create_session.assert_called_once_with(chat_id, chat_title, topic_id)
    
    @pytest.mark.asyncio
    async def test_is_session_active_false(self, session_service, mock_db_manager):
        chat_id = -1001234567890
        topic_id = None
        mock_db_manager.get_active_session_obj.return_value = None
        result = await session_service.is_session_active(chat_id, topic_id)
        assert result is False
    
    @pytest.mark.asyncio
    async def test_end_session_success(self, session_service, mock_db_manager):
        chat_id = -1001234567890
        session_id = 123
        mock_db_manager.end_session.return_value = None
        await session_service.end_session(session_id, chat_id)
        mock_db_manager.end_session.assert_called_once_with(session_id)
    
    @pytest.mark.asyncio
    async def test_is_session_active_true(self, session_service, mock_db_manager):
        chat_id = -1001234567890
        topic_id = None
        mock_db_manager.get_active_session_obj.return_value = {'id': 1}
        result = await session_service.is_session_active(chat_id, topic_id)
        assert result is True
    
    @pytest.mark.asyncio
    async def test_record_signout_success(self, session_service, mock_db_manager):
        chat_id = -1001234567890
        user_id = 987654321
        session_id = 123
        topic_id = None
        mock_db_manager.get_user_signout.return_value = None
        mock_db_manager.add_signout.return_value = True
        result = await session_service.record_signout(chat_id, user_id, session_id, topic_id)
        assert result is True
        mock_db_manager.add_signout.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_record_signout_already_signed_out(self, session_service, mock_db_manager):
        chat_id = -1001234567890
        user_id = 987654321
        session_id = 123
        topic_id = None
        mock_db_manager.get_user_signout.return_value = {'tg_id': user_id}
        result = await session_service.record_signout(chat_id, user_id, session_id, topic_id)
        assert result is False
        mock_db_manager.add_signout.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_get_session_defaulters(self, session_service, mock_db_manager):
        chat_id = -1001234567890
        session_id = 123
        mock_drops = [
            {'tg_id': 111, 'tg_username': 'user1'},
            {'tg_id': 222, 'tg_username': 'user2'},
            {'tg_id': 333, 'tg_username': 'user3'}
        ]
        mock_signouts = [
            {'tg_id': 111},
            {'tg_id': 333}
        ]
        mock_db_manager.get_drops_by_session.return_value = mock_drops
        mock_db_manager.get_session_signouts.return_value = mock_signouts
        defaulters = await session_service.get_session_defaulters(chat_id, session_id)
        assert len(defaulters) == 1
        assert defaulters[0]['user_id'] == 222
        assert defaulters[0]['username'] == 'user2'
    
    @pytest.mark.asyncio
    async def test_get_session_stats(self, session_service, mock_db_manager):
        chat_id = -1001234567890
        session_id = 123
        mock_db_manager.get_drops_by_session.return_value = [{'id': 1}, {'id': 2}, {'id': 3}]
        mock_db_manager.get_session_signouts.return_value = [{'id': 1}, {'id': 2}]
        stats = await session_service.get_session_stats(chat_id, session_id)
        assert stats['total_drops'] == 3
        assert stats['total_signouts'] == 2
        assert stats['defaulters_count'] == 1


if __name__ == '__main__':
    pytest.main([__file__])
