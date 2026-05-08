import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import reputation_service


class FakeAcquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return FakeAcquire(self.conn)


class FakeConnection:
    def __init__(self, *, fetchrow_rows=None, fetch_rows=None):
        self.fetchrow_rows = list(fetchrow_rows or [])
        self.fetch_rows = list(fetch_rows or [])
        self.execute_calls = []
        self.fetchrow_calls = []
        self.fetch_calls = []

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        if not self.fetchrow_rows:
            return None
        return self.fetchrow_rows.pop(0)

    async def fetch(self, query: str, *args):
        self.fetch_calls.append((query, args))
        if not self.fetch_rows:
            return []
        return self.fetch_rows.pop(0)

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return "UPDATE 1"


@pytest.mark.asyncio
async def test_record_reputation_event_inserts_event_and_clamps_user_score_update():
    user_id = str(uuid4())
    group_id = str(uuid4())
    event_id = uuid4()
    now = datetime.now(timezone.utc)
    conn = FakeConnection(
        fetchrow_rows=[
            {
                "id": event_id,
                "user_id": user_id,
                "group_id": group_id,
                "event_type": "cycle_completed",
                "score_change": 10,
                "description": "Completed a full group cycle.",
                "created_at": now,
            }
        ]
    )

    result = await reputation_service.record_reputation_event(
        conn,
        user_id=user_id,
        group_id=group_id,
        event_type="cycle_completed",
        description="Completed a full group cycle.",
    )

    assert result["score_change"] == 10
    assert conn.fetchrow_calls[0][1] == (user_id, group_id, "cycle_completed", 10, "Completed a full group cycle.")
    assert "LEAST(100, GREATEST(0" in conn.execute_calls[0][0]


@pytest.mark.asyncio
async def test_get_user_trust_score_returns_badge_and_history():
    user_id = uuid4()
    now = datetime.now(timezone.utc)
    conn = FakeConnection(
        fetchrow_rows=[{"id": user_id, "trust_score": 88}],
        fetch_rows=[
            [
                {
                    "id": uuid4(),
                    "user_id": user_id,
                    "group_id": None,
                    "event_type": "cycle_completed",
                    "score_change": 10,
                    "description": "Completed a full group cycle.",
                    "created_at": now,
                }
            ]
        ],
    )

    result = await reputation_service.get_user_trust_score(FakePool(conn), str(user_id))

    assert result["trust_score"] == 88
    assert result["badge"] == "gold"
    assert result["history"][0]["event_type"] == "cycle_completed"
