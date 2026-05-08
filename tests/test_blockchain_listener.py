from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.tasks.blockchain_listener import BlockchainEventListener, DecodedEvent, _money_from_units


class FakeConn:
    def __init__(self, *, users_by_wallet=None, group=None):
        self.users_by_wallet = {key.lower(): value for key, value in (users_by_wallet or {}).items()}
        self.group = group
        self.fetchrow_calls = []
        self.execute_calls = []

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        if "FROM users" in query:
            return self.users_by_wallet.get(args[0].lower())
        if "FROM emergency_fund_requests" in query and "SELECT id" in query:
            return {"id": uuid4()}
        if "FROM groups" in query:
            return self.group
        return None

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return "UPDATE 1"


def _listener() -> BlockchainEventListener:
    return object.__new__(BlockchainEventListener)


def test_money_from_units_converts_token_units_to_decimal_money():
    assert _money_from_units(123456789000000000000) == Decimal("123.46")


@pytest.mark.asyncio
async def test_contribution_received_upserts_confirmed_contribution():
    user_id = uuid4()
    group_id = uuid4()
    conn = FakeConn(
        users_by_wallet={"0x1111111111111111111111111111111111111111": {"id": user_id}},
    )
    event = DecodedEvent(
        name="ContributionReceived",
        address="0x2222222222222222222222222222222222222222",
        args={
            "roundNumber": 2,
            "memberAddress": "0x1111111111111111111111111111111111111111",
            "amount": 50000000000000000000,
            "timestamp": int(datetime(2026, 5, 8, tzinfo=timezone.utc).timestamp()),
        },
        tx_hash="0xabc",
        log_index=1,
        block_number=10,
    )

    await _listener()._handle_contribution_received(conn, {"id": group_id}, event)

    query, args = conn.execute_calls[0]
    assert "INSERT INTO contributions" in query
    assert args[0] == group_id
    assert args[1] == user_id
    assert args[2] == 2
    assert args[3] == Decimal("50.00")
    assert args[5] == "0xabc"


@pytest.mark.asyncio
async def test_emergency_vote_cast_records_vote_counts():
    user_id = uuid4()
    group_id = uuid4()
    conn = FakeConn(
        users_by_wallet={"0x1111111111111111111111111111111111111111": {"id": user_id}},
    )
    event = DecodedEvent(
        name="EmergencyVoteCast",
        address="0x2222222222222222222222222222222222222222",
        args={
            "requestId": 7,
            "voterAddress": "0x1111111111111111111111111111111111111111",
            "vote": True,
            "approvalCount": 2,
            "rejectionCount": 1,
        },
        tx_hash="0xdef",
        log_index=2,
        block_number=11,
    )

    await _listener()._handle_emergency_vote_cast(conn, {"id": group_id}, event)

    insert_call = conn.execute_calls[0]
    update_call = conn.execute_calls[1]
    assert "INSERT INTO emergency_fund_votes" in insert_call[0]
    assert insert_call[1][1] == user_id
    assert insert_call[1][2] == "approve"
    assert "UPDATE emergency_fund_requests" in update_call[0]
    assert update_call[1][2] == 2
    assert update_call[1][3] == 1
