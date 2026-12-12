from uuid import UUID

import pytest
from sqlalchemy import create_engine

from toolgate.cli import expired_reservations, main


def test_expired_held_reservations_are_ordered_before_limiting():
    with create_engine("sqlite://").connect() as conn:
        conn.connection.driver_connection.create_function("clock_timestamp", 0, lambda: 100)
        conn.exec_driver_sql("ATTACH DATABASE ':memory:' AS gateway")
        conn.exec_driver_sql(
            "CREATE TABLE gateway.calls (id TEXT, state TEXT, slot_held BOOLEAN, deadline INTEGER)"
        )
        conn.exec_driver_sql(
            "INSERT INTO gateway.calls VALUES (?, ?, ?, ?)",
            [
                (UUID(int=1).hex, "reserved", 1, 120),
                (UUID(int=2).hex, "running", 1, 1),
                (UUID(int=3).hex, "reserved", 0, 5),
                (UUID(int=4).hex, "reserved", 1, 100),
                (UUID(int=6).hex, "reserved", 1, 20),
                (UUID(int=5).hex, "reserved", 1, 20),
            ],
        )
        assert [uid.int for uid in conn.scalars(expired_reservations(1))] == [5]
        assert [uid.int for uid in conn.scalars(expired_reservations(4))] == [5, 6, 4]


def test_dry_run_requires_the_reserved_mode():
    with pytest.raises(SystemExit) as error:
        main(["reconcile", "--call-id", str(UUID(int=1)), "--dry-run"])
    assert error.value.code == 2


@pytest.mark.asyncio
async def test_preview_never_releases_or_contacts_tools(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    from toolgate.cli import reconcile

    db = MagicMock()
    db.close = AsyncMock()
    session = db.sessions.return_value.__aenter__.return_value
    session.scalars = AsyncMock(return_value=[UUID(int=1)])
    settings = SimpleNamespace(database_url="unused", total_timeout_seconds=2)
    monkeypatch.setattr("toolgate.config.Settings.from_env", lambda: settings)
    monkeypatch.setattr("toolgate.db.Database", lambda url: db)
    reaper = AsyncMock()
    monkeypatch.setattr("toolgate.reconcile.reap_reserved", reaper)
    result = await reconcile(SimpleNamespace(reserved=True, dry_run=True, limit=3))
    assert result == {"expired_candidates": 1, "limit": 3}
    reaper.assert_not_awaited()
    db.close.assert_awaited_once()
