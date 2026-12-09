from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from toolgate.budget import BudgetStore


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("used", "held", "expected"), [(1, 1, 2), (9, 0, 1), (4, 4, 0), (12, 0, 0)]
)
async def test_snapshot_counts_capacity_at_the_tighter_limit(used, held, expected):
    database = MagicMock()
    session = database.sessions.begin.return_value.__aenter__.return_value
    session.get = AsyncMock(return_value=SimpleNamespace(used=used))
    store = BudgetStore(database)
    store._lock_principal = AsyncMock(return_value=SimpleNamespace(daily_limit=10, max_inflight=3))
    store._now = AsyncMock(return_value=datetime(2026, 1, 1, tzinfo=UTC))
    store._held = AsyncMock(return_value=held)
    snapshot = await store.budget("demo")
    assert snapshot["available_now"] == expected
    assert snapshot["remaining"] == 10 - used
    store._held.assert_awaited_once_with(session, "demo")
