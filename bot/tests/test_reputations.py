"""
Tests for reputation system functionality.
"""

import pytest

# Suppress noisy RuntimeWarning from AsyncMock in this module
pytestmark = pytest.mark.filterwarnings(
    "ignore:coroutine .* never awaited:RuntimeWarning"
)
from unittest.mock import AsyncMock
from bot.services.reputation_service import ReputationService


class TestReputationService:
    """Test cases for ReputationService."""

    @pytest.fixture
    def mock_db_manager(self):
        """Create mock database manager."""
        return AsyncMock()

    @pytest.fixture
    def reputation_service(self, mock_db_manager):
        """Create ReputationService instance with mock dependencies."""
        return ReputationService(mock_db_manager)

    @pytest.mark.asyncio
    async def test_increment_reputation(self, reputation_service, mock_db_manager):
        user_id = 123456789
        mock_db_manager.update_reputation.return_value = 110
        result = await reputation_service.increment_reputation(user_id, 10, "drop")
        assert result == 110
        mock_db_manager.update_reputation.assert_called_once_with(user_id, 10)

    @pytest.mark.asyncio
    async def test_get_reputation(self, reputation_service, mock_db_manager):
        user_id = 123456789
        mock_db_manager.get_reputation.return_value = 50
        score = await reputation_service.get_reputation(user_id)
        assert score == 50
        mock_db_manager.get_reputation.assert_called_once_with(user_id)

    @pytest.mark.asyncio
    async def test_should_warn_and_global_ban(
        self, reputation_service, mock_db_manager
    ):
        user_id = 222
        mock_db_manager.get_reputation.return_value = -40
        warn = await reputation_service.should_warn(user_id)
        assert warn is True
        mock_db_manager.get_reputation.return_value = -60
        gb = await reputation_service.should_global_ban(user_id)
        assert gb is True

    @pytest.mark.asyncio
    async def test_get_group_leaderboard(self, reputation_service, mock_db_manager):
        chat_id = -1001234567890
        limit = 10
        mock_leaderboard = [{"user_id": 1, "points": 100}]
        mock_db_manager.get_leaderboard.return_value = mock_leaderboard
        lb = await reputation_service.get_group_leaderboard(chat_id, limit)
        assert lb == mock_leaderboard
        mock_db_manager.get_leaderboard.assert_called_once_with(chat_id, limit)

    @pytest.mark.asyncio
    async def test_get_topic_leaderboard(self, reputation_service, mock_db_manager):
        chat_id = -1001234567890
        topic_id = 12345
        limit = 10
        mock_leaderboard = [{"user_id": 1, "points": 80}]
        mock_db_manager.get_leaderboard.return_value = mock_leaderboard
        lb = await reputation_service.get_topic_leaderboard(chat_id, topic_id, limit)
        assert lb == mock_leaderboard
        mock_db_manager.get_leaderboard.assert_called_once_with(chat_id, limit)
