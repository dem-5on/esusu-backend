import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import swap_service


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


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
    def __init__(self, *, fetchrow_rows=None, fetchval_rows=None, fetch_rows=None):
        self.fetchrow_rows = list(fetchrow_rows or [])
        self.fetchval_rows = list(fetchval_rows or [])
        self.fetch_rows = list(fetch_rows or [])
        self.execute_calls = []
        self.fetchrow_calls = []
        self.fetchval_calls = []
        self.fetch_calls = []

    def transaction(self):
        return FakeTransaction()

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        if not self.fetchrow_rows:
            return None
        return self.fetchrow_rows.pop(0)

    async def fetchval(self, query: str, *args):
        self.fetchval_calls.append((query, args))
        if not self.fetchval_rows:
            return None
        return self.fetchval_rows.pop(0)

    async def fetch(self, query: str, *args):
        self.fetch_calls.append((query, args))
        if not self.fetch_rows:
            return []
        return self.fetch_rows.pop(0)

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return "UPDATE 2"


def _swap_row(swap_id, group_id, requester_id, target_id, status="pending"):
    now = datetime.now(timezone.utc)
    return {
        "id": swap_id,
        "group_id": group_id,
        "requester_id": requester_id,
        "requester_name": "Ama Mensah",
        "target_id": target_id,
        "target_name": "Kojo Boateng",
        "requester_position": 4,
        "target_position": 2,
        "status": status,
        "requested_at": now,
        "resolved_at": None,
    }


@pytest.mark.asyncio
async def test_request_position_swap_records_positions_and_notifies_target(monkeypatch):
    group_id = str(uuid4())
    requester_id = str(uuid4())
    target_id = str(uuid4())
    swap_id = uuid4()
    notifications = []
    conn = FakeConnection(
        fetchval_rows=[None],
        fetchrow_rows=[
            {"id": group_id, "name": "Market Circle", "status": "forming", "current_round": 1},
            {
                "user_id": requester_id,
                "payout_position": 4,
                "status": "active",
                "has_received_payout": False,
                "full_name": "Ama Mensah",
            },
            {
                "user_id": target_id,
                "payout_position": 2,
                "status": "active",
                "has_received_payout": False,
                "full_name": "Kojo Boateng",
            },
            _swap_row(swap_id, group_id, requester_id, target_id),
            _swap_row(swap_id, group_id, requester_id, target_id),
        ],
    )

    async def fake_notification(**kwargs):
        notifications.append(kwargs)
        return {}

    monkeypatch.setattr(swap_service, "create_notification", fake_notification)

    result = await swap_service.request_position_swap(FakePool(conn), group_id, requester_id, target_id)

    assert result["id"] == swap_id
    assert result["target_wait_delta"] == 2
    assert notifications[0]["user_id"] == target_id
    assert notifications[0]["metadata"]["new_position"] == 4


@pytest.mark.asyncio
async def test_accept_position_swap_swaps_member_positions(monkeypatch):
    group_id = uuid4()
    requester_id = uuid4()
    target_id = uuid4()
    swap_id = str(uuid4())
    notifications = []
    conn = FakeConnection(
        fetchrow_rows=[
            {
                **_swap_row(swap_id, group_id, requester_id, target_id),
                "group_name": "Market Circle",
                "group_status": "forming",
                "current_round": 1,
                "smart_contract_address": None,
            },
            {**_swap_row(swap_id, group_id, requester_id, target_id, status="accepted"), "resolved_at": datetime.now(timezone.utc)},
            {**_swap_row(swap_id, group_id, requester_id, target_id, status="accepted"), "resolved_at": datetime.now(timezone.utc)},
        ],
        fetch_rows=[
            [
                {"user_id": requester_id, "payout_position": 4, "status": "active", "has_received_payout": False},
                {"user_id": target_id, "payout_position": 2, "status": "active", "has_received_payout": False},
            ]
        ],
        fetchval_rows=[None, None],
    )

    async def fake_notification(**kwargs):
        notifications.append(kwargs)
        return {}

    monkeypatch.setattr(swap_service, "create_notification", fake_notification)

    result = await swap_service.accept_position_swap(FakePool(conn), swap_id, str(target_id))

    assert result["status"] == "accepted"
    assert "SET payout_position = CASE" in conn.execute_calls[0][0]
    assert conn.execute_calls[0][1][3] == 4
    assert conn.execute_calls[0][1][4] == 2
    assert notifications[0]["user_id"] == str(requester_id)


@pytest.mark.asyncio
async def test_active_group_rejects_swap_for_current_round_position():
    group_id = str(uuid4())
    requester_id = str(uuid4())
    target_id = str(uuid4())
    conn = FakeConnection(
        fetchrow_rows=[
            {"id": group_id, "name": "Market Circle", "status": "active", "current_round": 2},
            {
                "user_id": requester_id,
                "payout_position": 2,
                "status": "active",
                "has_received_payout": False,
                "full_name": "Ama Mensah",
            },
            {
                "user_id": target_id,
                "payout_position": 4,
                "status": "active",
                "has_received_payout": False,
                "full_name": "Kojo Boateng",
            },
        ],
    )

    with pytest.raises(ValueError, match="Current or past payout positions"):
        await swap_service.request_position_swap(FakePool(conn), group_id, requester_id, target_id)
