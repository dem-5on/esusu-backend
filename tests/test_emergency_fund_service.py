import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import emergency_fund_service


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
    def __init__(self, *, fetchrow_rows=None, fetchval_rows=None):
        self.fetchrow_rows = list(fetchrow_rows or [])
        self.fetchval_rows = list(fetchval_rows or [])
        self.fetchrow_calls = []
        self.fetchval_calls = []
        self.execute_calls = []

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
        return []

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return "UPDATE 1"


@pytest.mark.asyncio
async def test_create_emergency_request_validates_category_and_vote_threshold():
    group_id = str(uuid4())
    requester_id = str(uuid4())
    request_id = uuid4()
    now = datetime.now(timezone.utc)
    conn = FakeConnection(
        fetchval_rows=[1, 5],
        fetchrow_rows=[
            {
                "id": group_id,
                "status": "active",
                "emergency_fund_balance": Decimal("250.00"),
                "emergency_fund_categories": ["Medical", "Funeral"],
            },
            {
                "id": request_id,
                "group_id": group_id,
                "requester_id": requester_id,
                "amount": Decimal("50.00"),
                "category": "Medical",
                "reason": "Clinic bill",
                "status": "pending",
                "votes_required": 4,
                "votes_received": 0,
                "rejection_votes": 0,
                "celo_tx_hash": None,
                "created_at": now,
                "resolved_at": None,
            },
            {
                "id": request_id,
                "group_id": group_id,
                "requester_id": requester_id,
                "requester_name": "Ama Mensah",
                "amount": Decimal("50.00"),
                "category": "Medical",
                "reason": "Clinic bill",
                "status": "pending",
                "votes_required": 4,
                "votes_received": 0,
                "rejection_votes": 0,
                "celo_tx_hash": None,
                "created_at": now,
                "resolved_at": None,
            },
        ],
    )

    result = await emergency_fund_service.create_emergency_fund_request(
        FakePool(conn),
        group_id,
        requester_id,
        Decimal("50"),
        "Medical",
        "Clinic bill",
    )

    assert result["votes_required"] == 4
    assert result["requester_name"] == "Ama Mensah"


@pytest.mark.asyncio
async def test_approval_vote_releases_funds_and_records_advance():
    group_id = uuid4()
    request_id = str(uuid4())
    voter_id = str(uuid4())
    requester_id = uuid4()
    now = datetime.now(timezone.utc)
    conn = FakeConnection(
        fetchval_rows=[1, None, 3],
        fetchrow_rows=[
            {
                "id": request_id,
                "group_id": group_id,
                "requester_id": requester_id,
                "amount": Decimal("75.00"),
                "category": "Medical",
                "reason": "Medication",
                "status": "pending",
                "votes_required": 2,
                "votes_received": 1,
                "rejection_votes": 0,
                "emergency_fund_balance": Decimal("100.00"),
                "created_at": now,
                "resolved_at": None,
            },
            {
                "id": request_id,
                "group_id": group_id,
                "requester_id": requester_id,
                "amount": Decimal("75.00"),
                "category": "Medical",
                "reason": "Medication",
                "status": "approved",
                "votes_required": 2,
                "votes_received": 2,
                "rejection_votes": 0,
                "created_at": now,
                "resolved_at": now,
            },
            {
                "id": request_id,
                "group_id": group_id,
                "requester_id": requester_id,
                "requester_name": "Ama Mensah",
                "amount": Decimal("75.00"),
                "category": "Medical",
                "reason": "Medication",
                "status": "approved",
                "votes_required": 2,
                "votes_received": 2,
                "rejection_votes": 0,
                "celo_tx_hash": None,
                "created_at": now,
                "resolved_at": now,
            },
        ],
    )

    result = await emergency_fund_service.vote_on_emergency_fund_request(
        FakePool(conn),
        request_id,
        voter_id,
        "approve",
    )

    assert result["status"] == "approved"
    assert any("emergency_fund_balance = emergency_fund_balance - $2" in call[0] for call in conn.execute_calls)
    assert any("emergency_advance = emergency_advance + $3" in call[0] for call in conn.execute_calls)
