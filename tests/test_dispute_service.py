import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import dispute_service


class FakeAcquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return FakeAcquire(self.conn)


class FakeConnection:
    def __init__(self, *, fetchval_rows=None, fetchrow_rows=None, fetch_rows=None):
        self.fetchval_rows = list(fetchval_rows or [])
        self.fetchrow_rows = list(fetchrow_rows or [])
        self.fetch_rows = list(fetch_rows or [])
        self.fetchval_calls = []
        self.fetchrow_calls = []
        self.fetch_calls = []
        self.execute_calls = []

    def transaction(self):
        return FakeTransaction()

    async def fetchval(self, query: str, *args):
        self.fetchval_calls.append((query, args))
        if not self.fetchval_rows:
            return None
        return self.fetchval_rows.pop(0)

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


def dispute_row(*, status="open", dispute_type="missed_payment"):
    now = datetime.now(timezone.utc)
    return {
        "id": uuid4(),
        "group_id": uuid4(),
        "raised_by": uuid4(),
        "against_user": uuid4(),
        "dispute_type": dispute_type,
        "description": "Member did not follow circle rules.",
        "evidence_path": None,
        "status": status,
        "resolution": None,
        "reviewed_by": None,
        "reviewed_by_name": None,
        "escalated_at": None,
        "created_at": now,
        "resolved_at": None,
        "raised_by_name": "Raiser",
        "against_user_name": "Target",
    }


@pytest.mark.asyncio
async def test_mark_dispute_under_review_requires_admin():
    conn = FakeConnection(fetchval_rows=[None])

    with pytest.raises(PermissionError, match="Only the group admin"):
        await dispute_service.mark_dispute_under_review(
            FakePool(conn),
            str(uuid4()),
            str(uuid4()),
            str(uuid4()),
        )


@pytest.mark.asyncio
async def test_mark_dispute_under_review_updates_status_and_notifies(monkeypatch):
    row = dispute_row(status="under_review")
    conn = FakeConnection(fetchval_rows=[1], fetchrow_rows=[{"id": row["id"]}, row])
    notifications = []

    async def fake_create_notification(*args, **kwargs):
        notifications.append(kwargs)
        return {}

    monkeypatch.setattr(dispute_service, "create_notification", fake_create_notification)

    result = await dispute_service.mark_dispute_under_review(
        FakePool(conn),
        str(row["group_id"]),
        str(row["id"]),
        str(uuid4()),
        note="Checking payment records.",
    )

    assert result["status"] == "under_review"
    assert conn.fetchrow_calls[0][1][3] == "Checking payment records."
    assert len(notifications) == 2
    assert {item["user_id"] for item in notifications} == {str(row["raised_by"]), str(row["against_user"])}


@pytest.mark.asyncio
async def test_resolve_dispute_records_reputation_for_confirmed_dispute(monkeypatch):
    existing = dispute_row(status="under_review")
    existing["dispute_type"] = "rule_violation"
    resolved = {**existing, "status": "resolved", "resolution": "Admin confirmed the complaint.", "resolved_at": datetime.now(timezone.utc)}
    conn = FakeConnection(
        fetchval_rows=[1],
        fetchrow_rows=[existing, {"id": existing["id"]}, {"id": uuid4()}, resolved],
    )
    notifications = []

    async def fake_create_notification(*args, **kwargs):
        notifications.append(kwargs)
        return {}

    monkeypatch.setattr(dispute_service, "create_notification", fake_create_notification)

    result = await dispute_service.resolve_dispute(
        FakePool(conn),
        str(existing["group_id"]),
        str(existing["id"]),
        str(uuid4()),
        outcome="resolved",
        resolution="Admin confirmed the complaint.",
    )

    assert result["status"] == "resolved"
    assert conn.fetchrow_calls[2][1][2] == "confirmed_dispute"
    assert conn.fetchrow_calls[2][1][3] == -8
    assert len(notifications) == 2


@pytest.mark.asyncio
async def test_resolve_dispute_rejects_finalized_dispute():
    existing = dispute_row(status="resolved")
    conn = FakeConnection(fetchval_rows=[1], fetchrow_rows=[existing])

    with pytest.raises(ValueError, match="already finalized"):
        await dispute_service.resolve_dispute(
            FakePool(conn),
            str(existing["group_id"]),
            str(existing["id"]),
            str(uuid4()),
            outcome="dismissed",
            resolution="Already handled.",
        )
