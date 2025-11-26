import os
import asyncio
import pytest

from bot.database.db_manager import DatabaseManager


@pytest.mark.asyncio
async def test_set_get_support_username(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_file = str(data_dir / "bot_test.db")

    db = DatabaseManager(db_file)
    # init may be heavy; config table is created on demand
    ok = await db.set_support_username('support_admin')
    assert ok
    val = await db.get_support_username()
    assert val == 'support_admin'
