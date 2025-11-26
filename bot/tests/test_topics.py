"""
Tests for topic management functionality.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime
from bot.services.topic_service import TopicService
from bot.database.db_manager import DatabaseManager
from bot.utils.constants import MODE_SESSION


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
        chat_id = -1001234567890
        topic_id = 12345
        mode = MODE_SESSION
        await topic_service.set_topic_mode(topic_id, chat_id, mode)
        mock_db_manager.update_topic_mode.assert_called_once_with(topic_id, chat_id, mode)
    
    @pytest.mark.asyncio
    async def test_approve_topic_success(self, topic_service, mock_db_manager):
        topic_id = 12345
        await topic_service.approve_topic(topic_id, True)
        mock_db_manager.approve_topic.assert_called_once_with(topic_id, True)
    
    @pytest.mark.asyncio
    async def test_is_topic_approved(self, topic_service, mock_db_manager):
        chat_id = -1001234567890
        topic_id = 12345
        mock_db_manager.get_topic.return_value = {'approved': True}
        ok = await topic_service.is_topic_approved(topic_id, chat_id)
        assert ok is True
    
    @pytest.mark.asyncio
    async def test_get_topic(self, topic_service, mock_db_manager):
        chat_id = -1001234567890
        topic_id = 12345
        mock_topic = {'topic_id': topic_id, 'mode': MODE_SESSION}
        mock_db_manager.get_topic.return_value = mock_topic
        cfg = await topic_service.get_topic(topic_id, chat_id)
        assert cfg == mock_topic
        mock_db_manager.get_topic.assert_called_once_with(topic_id, chat_id)
    
    @pytest.mark.asyncio
    async def test_parse_links_mode(self, topic_service):
        assert topic_service.parse_links_mode("links:20") == 20
        assert topic_service.parse_links_mode("links:30") == 30
        assert topic_service.parse_links_mode("session") is None
    
    @pytest.mark.asyncio
    async def test_is_topic_approved_not_found(self, topic_service, mock_db_manager):
        chat_id = -1001234567890
        topic_id = 12345
        mock_db_manager.get_topic.return_value = None
        ok = await topic_service.is_topic_approved(topic_id, chat_id)
        assert ok is False
    
    @pytest.mark.asyncio
    async def test_register_topic(self, topic_service, mock_db_manager):
        chat_id = -1001234567890
        topic_id = 12345
        await topic_service.register_topic(topic_id, chat_id, topic_name="", auto_approve=True)
        mock_db_manager.create_topic.assert_called_once()
    
    
