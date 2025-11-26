import pytest
import warnings

from bot.services.reaction_service import ReactionService, ConfigurationError


class DummyDBPath:
    def __init__(self, path):
        self.db_path = path


class DummyDBFile:
    def __init__(self, path):
        self.db_file = path


class DummyDBNone:
    pass


def test_init_with_db_path():
    db = DummyDBPath('./data/test.db')
    svc = ReactionService(db)
    assert svc.db_path == './data/test.db'


def test_init_with_db_file_deprecated_warning():
    db = DummyDBFile('./data/test.db')
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        svc = ReactionService(db)
        assert svc.db_path == './data/test.db'
        assert any(issubclass(wi.category, DeprecationWarning) for wi in w)


def test_init_missing_attribute_raises():
    db = DummyDBNone()
    with pytest.raises(ConfigurationError):
        ReactionService(db)


@pytest.mark.asyncio
async def test_connect_uses_validated_path(monkeypatch):
    db = DummyDBPath('./data/test.db')
    svc = ReactionService(db)
    captured = {}

    async def fake_connect(path, timeout=30):
        captured['path'] = path
        class DummyConn:
            async def execute(self, *args, **kwargs):
                class DummyCursor:
                    async def fetchone(self):
                        return (0,)
                return DummyCursor()
            async def commit(self):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, exc_type, exc, tb):
                return False
        return DummyConn()

    monkeypatch.setattr('bot.services.reaction_service.aiosqlite.connect', fake_connect)

    # Invoke a method that connects
    count = await svc.get_reaction_count(1)
    assert captured['path'] == './data/test.db'
    assert isinstance(count, int)
