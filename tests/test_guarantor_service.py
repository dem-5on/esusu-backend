import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import guarantor_service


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

    def transaction(self):
        return FakeTransaction()

    async def fetchrow(self, query: str, *args):
        if not self.fetchrow_rows:
            return None
        return self.fetchrow_rows.pop(0)

    async def fetchval(self, query: str, *args):
        if not self.fetchval_rows:
            return None
        return self.fetchval_rows.pop(0)

    async def fetch(self, query: str, *args):
        if not self.fetch_rows:
            return []
        return self.fetch_rows.pop(0)

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return "UPDATE 1"


@pytest.mark.asyncio
async def test_create_guarantor_debt_uses_inviter_and_updates_member_balance():
    group_id = str(uuid4())
    admin_id = str(uuid4())
    guarantor_id = uuid4()
    defaulter_id = uuid4()
    debt_id = uuid4()
    now = datetime.now(timezone.utc)
    conn = FakeConnection(
        fetchval_rows=[1],
        fetchrow_rows=[
            {"user_id": defaulter_id, "invited_by": guarantor_id},
            {
                "id": debt_id,
                "group_id": group_id,
                "guarantor_id": guarantor_id,
                "defaulter_id": defaulter_id,
                "original_amount": Decimal("80.00"),
                "remaining_amount": Decimal("80.00"),
                "amount_recovered": Decimal("0.00"),
                "status": "outstanding",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": uuid4(),
                "user_id": defaulter_id,
                "group_id": group_id,
                "event_type": "default",
                "score_change": -15,
                "description": "Defaulted on a group contribution.",
                "created_at": now,
            },
            {
                "id": uuid4(),
                "user_id": guarantor_id,
                "group_id": group_id,
                "event_type": "invitee_defaulted",
                "score_change": -5,
                "description": "An invited member defaulted on a group contribution.",
                "created_at": now,
            },
            {
                "id": debt_id,
                "group_id": group_id,
                "guarantor_id": guarantor_id,
                "guarantor_name": "Kojo",
                "defaulter_id": defaulter_id,
                "defaulter_name": "Ama",
                "original_amount": Decimal("80.00"),
                "remaining_amount": Decimal("80.00"),
                "amount_recovered": Decimal("0.00"),
                "status": "outstanding",
                "created_at": now,
                "updated_at": now,
            },
        ],
    )

    result = await guarantor_service.create_guarantor_debt(
        FakePool(conn),
        group_id,
        admin_id,
        str(defaulter_id),
        Decimal("80"),
    )

    assert result["guarantor_id"] == guarantor_id
    assert any("guarantor_debt = guarantor_debt + $3" in call[0] for call in conn.execute_calls)
    assert any("trust_score = LEAST" in call[0] for call in conn.execute_calls)


@pytest.mark.asyncio
async def test_recover_guarantor_debt_applies_fifo_and_resolves_paid_debt():
    first_debt = uuid4()
    second_debt = uuid4()
    conn = FakeConnection(
        fetch_rows=[
            [
                {"id": first_debt, "remaining_amount": Decimal("30.00")},
                {"id": second_debt, "remaining_amount": Decimal("50.00")},
            ]
        ]
    )

    recovered = await guarantor_service.recover_guarantor_debt(
        conn,
        str(uuid4()),
        str(uuid4()),
        Decimal("45.00"),
    )

    assert recovered == Decimal("45.00")
    assert conn.execute_calls[0][1][1] == Decimal("0.00")
    assert conn.execute_calls[0][1][3] == "resolved"
    assert conn.execute_calls[1][1][1] == Decimal("35.00")
