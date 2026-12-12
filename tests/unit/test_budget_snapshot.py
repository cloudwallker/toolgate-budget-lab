from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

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
    store._held = AsyncMock(return_value=held)
    snapshot = await store.budget("demo")
    assert snapshot["available_now"] == expected
    assert snapshot["remaining"] == 10 - used
    assert snapshot["blocked_by"] == reasons
    assert snapshot["daily_reset_at"] == "2027-01-01T00:00:00+00:00"
    store._held.assert_awaited_once_with(session, "demo")
