import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.integrations.kotani_pay import KotaniCollectionResult
from app.services import contribution_service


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
    def __init__(self, *, fetchrow_rows=None, fetchval_rows=None, fetch_rows=None):
        self.fetchrow_rows = list(fetchrow_rows or [])
        self.fetchval_rows = list(fetchval_rows or [])
        self.fetch_rows = list(fetch_rows or [])
        self.fetchrow_calls = []
        self.fetchval_calls = []
        self.fetch_calls = []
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
        self.fetch_calls.append((query, args))
        if not self.fetch_rows:
            return []
        return self.fetch_rows.pop(0)

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return "UPDATE 1"


class FakeKotaniProvider:
    def __init__(self):
        self.requests = []

    async def initiate_collection(self, request):
        self.requests.append(request)
        return KotaniCollectionResult(
            reference="kotani-ref-1",
            status="pending",
            message="MoMo debit request initiated.",
        )


@pytest.mark.asyncio
async def test_initiate_contribution_creates_pending_collection(monkeypatch):
    monkeypatch.setattr(contribution_service.settings, "CONTRIBUTION_TRANSACTION_FEE_RATE", "0.015")

    group_id = str(uuid4())
    user_id = str(uuid4())
    contribution_id = uuid4()
    now = datetime.now(timezone.utc)
    conn = FakeConnection(
        fetchrow_rows=[
            {
                "id": group_id,
                "name": "Market Circle",
                "contribution_amount": Decimal("100.00"),
                "currency": "GHS",
                "frequency": "weekly",
                "status": "active",
                "current_round": 1,
                "cycle_start_date": now,
            },
            {"user_id": user_id, "status": "active"},
            {"momo_number": "233551234567", "momo_provider": "mtn_gh"},
            None,
            {
                "id": contribution_id,
                "group_id": group_id,
                "member_id": user_id,
                "round_number": 1,
                "amount": Decimal("100.00"),
                "platform_fee": Decimal("1.50"),
                "momo_transaction_id": "kotani-ref-1",
                "celo_tx_hash": None,
                "status": "pending",
                "due_date": now,
                "paid_at": None,
                "created_at": now,
            },
        ]
    )
    provider = FakeKotaniProvider()

    result = await contribution_service.initiate_contribution(
        FakePool(conn),
        group_id,
        user_id,
        provider=provider,
    )

    assert result["status"] == "pending"
    assert result["platform_fee"] == Decimal("1.50")
    assert result["total_amount"] == Decimal("101.50")
    assert result["momo_transaction_id"] == "kotani-ref-1"
    assert provider.requests[0].amount == Decimal("101.50")
    assert provider.requests[0].momo_number == "233551234567"


@pytest.mark.asyncio
async def test_initiate_contribution_requires_active_group():
    conn = FakeConnection(
        fetchrow_rows=[
            {
                "id": str(uuid4()),
                "name": "Market Circle",
                "contribution_amount": Decimal("100.00"),
                "currency": "GHS",
                "frequency": "weekly",
                "status": "forming",
                "current_round": 0,
                "cycle_start_date": None,
            },
        ]
    )

    with pytest.raises(ValueError, match="after the cycle starts"):
        await contribution_service.initiate_contribution(
            FakePool(conn),
            str(uuid4()),
            str(uuid4()),
            provider=FakeKotaniProvider(),
        )


@pytest.mark.asyncio
async def test_group_contributions_require_membership():
    conn = FakeConnection(fetchval_rows=[None])

    with pytest.raises(PermissionError, match="member of this group"):
        await contribution_service.get_group_contributions(
            FakePool(conn),
            str(uuid4()),
            str(uuid4()),
        )


@pytest.mark.asyncio
async def test_confirm_contribution_by_reference_marks_paid():
    contribution_id = uuid4()
    now = datetime.now(timezone.utc)
    conn = FakeConnection(
        fetchrow_rows=[
            {
                "id": contribution_id,
                "group_id": str(uuid4()),
                "member_id": str(uuid4()),
                "round_number": 1,
                "amount": Decimal("100.00"),
                "platform_fee": Decimal("1.50"),
                "momo_transaction_id": "kotani-ref-1",
                "celo_tx_hash": None,
                "status": "pending",
                "due_date": now,
                "paid_at": None,
                "created_at": now,
            },
            {
                "id": contribution_id,
                "group_id": str(uuid4()),
                "member_id": str(uuid4()),
                "round_number": 1,
                "amount": Decimal("100.00"),
                "platform_fee": Decimal("1.50"),
                "momo_transaction_id": "kotani-ref-1",
                "celo_tx_hash": "0xabc",
                "status": "confirmed",
                "due_date": now,
                "paid_at": now,
                "created_at": now,
            },
            {
                "id": uuid4(),
                "user_id": str(uuid4()),
                "group_id": str(uuid4()),
                "event_type": "on_time_payment",
                "score_change": 2,
                "description": "On-time contribution for round 1.",
                "created_at": now,
            },
        ]
    )

    result = await contribution_service.confirm_contribution_by_reference(
        FakePool(conn),
        "kotani-ref-1",
        status="confirmed",
        celo_tx_hash="0xabc",
    )

    assert result["status"] == "confirmed"
    assert result["celo_tx_hash"] == "0xabc"
    assert conn.fetchrow_calls[1][1] == ("confirmed", "0xabc", "kotani-ref-1")
    assert conn.execute_calls[0][1][1] == 2
