import asyncio
import pytest
import aiosqlite
from bot.database.db_manager import DatabaseManager

@pytest.fixture
async def db_manager():
    """Fixture to create and teardown a temporary database for testing."""
    db_path = ":memory:"
    dbm = DatabaseManager(db_path)
    await dbm.init_db()
    yield dbm

@pytest.mark.asyncio
async def test_has_duplicate_drop(db_manager: DatabaseManager):
    """Test the has_duplicate_drop function."""
    session_id = 123
    chat_id = 456
    tg_id = 789
    status_id = "12345"
    link = f"https://twitter.com/user/status/{status_id}"

    # Add a drop
    await db_manager.add_drop(session_id, chat_id, tg_id, "test_user", "test_x_user", link)

    # Check for duplicates
    assert await db_manager.has_duplicate_drop(session_id, chat_id, status_id)
    assert not await db_manager.has_duplicate_drop(session_id, chat_id, "67890")
    assert not await db_manager.has_duplicate_drop(session_id, chat_id, "1234") 
