from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine

from toolgate.budget import BudgetStore


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("used", "held", "expected", "reasons"),
    [
        (1, 1, 2, []),
        (9, 0, 1, []),
        (4, 4, 0, ["CONCURRENCY_EXHAUSTED"]),
        (12, 0, 0, ["DAILY_BUDGET_EXHAUSTED"]),
        (10, 3, 0, ["DAILY_BUDGET_EXHAUSTED", "CONCURRENCY_EXHAUSTED"]),
    ],
)
async def test_snapshot_counts_capacity_at_the_tighter_limit(used, held, expected, reasons):
    database = MagicMock()
    session = database.sessions.begin.return_value.__aenter__.return_value
    session.get = AsyncMock(return_value=SimpleNamespace(used=used))
    store = BudgetStore(database)
    store._lock_principal = AsyncMock(return_value=SimpleNamespace(daily_limit=10, max_inflight=3))
    store._now = AsyncMock(return_value=datetime(2026, 12, 31, 23, 59, 59, 1, tzinfo=UTC))
    result = MagicMock()
    result.all.return_value = [("running", held)] if held else []
    session.execute = AsyncMock(return_value=result)
    snapshot = await store.budget("demo")
    assert snapshot["available_now"] == expected
    assert snapshot["remaining"] == 10 - used
    assert snapshot["blocked_by"] == reasons
    assert snapshot["daily_reset_at"] == "2027-01-01T00:00:00+00:00"
    assert snapshot["inflight_by_state"] == {
        "reserved": 0,
        "dispatching": 0,
        "running": held,
        "unknown": 0,
    }
    assert snapshot["inflight"] == held
    session.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_breakdown_query_excludes_released_and_other_principal_calls():
    database = MagicMock()
    session = database.sessions.begin.return_value.__aenter__.return_value
    session.get = AsyncMock(return_value=None)
    store = BudgetStore(database, clock=lambda: datetime(2026, 10, 1, tzinfo=UTC))
    store._lock_principal = AsyncMock(return_value=SimpleNamespace(daily_limit=10, max_inflight=5))
    # Execute the actual grouped SQL against a minimal local fixture.
    with create_engine("sqlite://").connect() as conn:
        conn.exec_driver_sql("ATTACH DATABASE ':memory:' AS gateway")
        conn.exec_driver_sql(
            "CREATE TABLE gateway.calls (principal_id TEXT, state TEXT, slot_held BOOLEAN)"
        )
        conn.exec_driver_sql(
            "INSERT INTO gateway.calls VALUES (?, ?, ?)",
            [
                ("demo", "reserved", 1),
                ("demo", "dispatching", 1),
                ("demo", "unknown", 1),
                ("demo", "unknown", 1),
                ("demo", "succeeded", 0),
                ("other", "running", 1),
            ],
        )
        session.execute = AsyncMock(side_effect=conn.execute)
        snapshot = await store.budget("demo")
    assert snapshot["inflight_by_state"] == {
        "reserved": 1,
        "dispatching": 1,
        "running": 0,
        "unknown": 2,
    }
    assert snapshot["inflight"] == 4
    assert snapshot["available_now"] == 1
