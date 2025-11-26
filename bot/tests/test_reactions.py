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
        return AsyncMock()
    
    @pytest.fixture
    def reaction_service(self, mock_db_manager):
        """Create ReactionService instance with mock dependencies."""
        return ReactionService(mock_db_manager)
    
    @pytest.mark.asyncio
    async def test_has_sufficient_reactions_true(self, reaction_service, mock_db_manager, monkeypatch):
        user_id = 123456789
        topic_id = 12345
        required = 3
        async def fake_last(user_id_arg, topic_id_arg):
            return "2024-01-01T10:00:00"
        async def fake_count(user_id_arg, topic_id_arg, since):
            return 3
        monkeypatch.setattr(reaction_service, 'get_last_accepted_timestamp', fake_last)
        monkeypatch.setattr(reaction_service, 'count_user_reactions_since', fake_count)
        ok = await reaction_service.has_sufficient_reactions(user_id, topic_id, required)
        assert ok is True
    
    @pytest.mark.asyncio
    async def test_has_sufficient_reactions_false(self, reaction_service, mock_db_manager, monkeypatch):
        user_id = 123456789
        topic_id = 12345
        required = 5
        async def fake_last(user_id_arg, topic_id_arg):
            return "2024-01-01T10:00:00"
        async def fake_count(user_id_arg, topic_id_arg, since):
            return 2
        monkeypatch.setattr(reaction_service, 'get_last_accepted_timestamp', fake_last)
        monkeypatch.setattr(reaction_service, 'count_user_reactions_since', fake_count)
        ok = await reaction_service.has_sufficient_reactions(user_id, topic_id, required)
        assert ok is False
    
