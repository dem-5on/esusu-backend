import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.integrations.kotani_pay import KotaniOfframpResult
from app.services import payout_service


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
        self.fetchrow_calls = []
        self.fetchval_calls = []
        self.fetch_calls = []
        self.execute_calls = []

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

    async def initiate_offramp(self, request):
        self.requests.append(request)
        return KotaniOfframpResult(
            reference="offramp-ref-1",
            momo_transaction_id="momo-ref-1",
            status="completed",
            message="Payout sent.",
        )


@pytest.mark.asyncio
async def test_get_next_payout_reports_readiness():
    group_id = uuid4()
    recipient_id = uuid4()
    conn = FakeConnection(
        fetchval_rows=[1, 3, 3],
        fetchrow_rows=[
            {
                "id": group_id,
                "contribution_amount": Decimal("100.00"),
                "current_round": 2,
                "status": "active",
            },
            {
                "user_id": recipient_id,
                "payout_position": 2,
                "full_name": "Ama Mensah",
            },
        ],
    )

    result = await payout_service.get_next_payout(FakePool(conn), str(group_id), str(uuid4()))

    assert result["recipient_id"] == recipient_id
    assert result["expected_gross_amount"] == Decimal("300.00")
    assert result["ready"] is True


@pytest.mark.asyncio
async def test_release_round_payout_advances_group_round(monkeypatch):
    group_id = str(uuid4())
    admin_id = str(uuid4())
    recipient_id = uuid4()
    now = datetime.now(timezone.utc)
    conn = FakeConnection(
        fetchval_rows=[3],
        fetchrow_rows=[
            {
                "id": group_id,
                "name": "Market Circle",
                "admin_id": admin_id,
                "contribution_amount": Decimal("100.00"),
                "currency": "GHS",
                "current_round": 1,
                "status": "active",
            },
            None,
            {
                "user_id": recipient_id,
                "payout_position": 1,
                "guarantor_debt": Decimal("0.00"),
                "emergency_advance": Decimal("0.00"),
                "full_name": "Ama Mensah",
                "momo_number": "233551234567",
                "momo_provider": "mtn_gh",
            },
            {
                "confirmed_count": 3,
                "gross_amount": Decimal("300.00"),
            },
            {
                "id": uuid4(),
                "group_id": group_id,
                "recipient_id": recipient_id,
                "round_number": 1,
                "gross_amount": Decimal("300.00"),
                "platform_fee_collected": Decimal("0.00"),
                "guarantor_deduction": Decimal("0.00"),
                "emergency_deduction": Decimal("0.00"),
                "net_amount": Decimal("300.00"),
                "celo_tx_hash": None,
                "momo_transaction_id": "momo-ref-1",
                "kotani_reference": "offramp-ref-1",
                "status": "completed",
                "released_at": now,
                "delivered_at": now,
                "created_at": now,
            },
        ],
    )

    async def noop_notification(**kwargs):
        return {}

    monkeypatch.setattr(payout_service, "create_notification", noop_notification)
    provider = FakeKotaniProvider()

    result = await payout_service.release_round_payout(
        FakePool(conn),
        group_id,
        admin_id,
        provider=provider,
    )

    assert result["status"] == "completed"
    assert result["recipient_name"] == "Ama Mensah"
    assert provider.requests[0].amount == Decimal("300.00")
    assert "current_round = current_round + 1" in conn.execute_calls[-1][0]


@pytest.mark.asyncio
async def test_release_round_payout_requires_all_confirmed_contributions():
    group_id = str(uuid4())
    admin_id = str(uuid4())
    conn = FakeConnection(
        fetchval_rows=[3],
        fetchrow_rows=[
            {
                "id": group_id,
                "name": "Market Circle",
                "admin_id": admin_id,
                "contribution_amount": Decimal("100.00"),
                "currency": "GHS",
                "current_round": 1,
                "status": "active",
            },
            None,
            {
                "user_id": uuid4(),
                "payout_position": 1,
                "guarantor_debt": Decimal("0.00"),
                "emergency_advance": Decimal("0.00"),
                "full_name": "Ama Mensah",
                "momo_number": "233551234567",
                "momo_provider": "mtn_gh",
            },
            {
                "confirmed_count": 2,
                "gross_amount": Decimal("200.00"),
            },
        ],
    )

    with pytest.raises(ValueError, match="confirmed contributions"):
        await payout_service.release_round_payout(
            FakePool(conn),
            group_id,
            admin_id,
            provider=FakeKotaniProvider(),
        )
