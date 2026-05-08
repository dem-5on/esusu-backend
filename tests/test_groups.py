import sys
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.schemas.group import GroupCreate, GroupResponse, GroupUpdate
from app.services import group_service


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeConnection:
    def __init__(
        self,
        *,
        admin_row: dict | None,
        group_row: dict | None,
        fetchval_map: dict[tuple[str, tuple], object] | None = None,
        fetch_map: dict[str, list[dict]] | None = None,
        update_group_row: dict | None = None,
    ):
        self.admin_row = admin_row
        self.group_row = group_row
        self.fetchval_map = fetchval_map or {}
        self.fetch_map = fetch_map or {}
        self.update_group_row = update_group_row
        self.fetchrow_calls: list[tuple[str, tuple]] = []
        self.execute_calls: list[tuple[str, tuple]] = []
        self.fetch_calls: list[tuple[str, tuple]] = []
        self.fetchval_calls: list[tuple[str, tuple]] = []

    def transaction(self):
        return FakeTransaction()

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        if "FROM users" in query:
            return self.admin_row
        if "INSERT INTO groups" in query:
            return self.group_row
        if "FROM groups" in query and "FOR UPDATE" in query:
            return self.group_row
        if "SELECT id, name, admin_id, status, smart_contract_address" in query:
            return self.group_row
        if "SELECT id, admin_id, status, smart_contract_address" in query:
            return self.group_row
        if "UPDATE groups" in query and "RETURNING *" in query:
            return self.update_group_row
        if query.strip() == "SELECT * FROM groups WHERE id = $1":
            return self.group_row
        raise AssertionError(f"Unexpected fetchrow query: {query}")

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return "INSERT 0 1"

    async def fetchval(self, query: str, *args):
        self.fetchval_calls.append((query, args))
        for key, value in self.fetchval_map.items():
            pattern, pattern_args = key
            if pattern in query and pattern_args == args:
                return value
        raise AssertionError(f"Unexpected fetchval query: {query} args={args}")

    async def fetch(self, query: str, *args):
        self.fetch_calls.append((query, args))
        for pattern, rows in self.fetch_map.items():
            if pattern in query:
                return rows
        raise AssertionError(f"Unexpected fetch query: {query}")


class FakeAcquire:
    def __init__(self, conn: FakeConnection):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakePool:
    def __init__(self, conn: FakeConnection):
        self.conn = conn

    def acquire(self):
        return FakeAcquire(self.conn)


@pytest.mark.asyncio
async def test_create_group_enforces_approved_kyc(monkeypatch):
    conn = FakeConnection(
        admin_row={"id": "user-1", "full_name": "Admin", "kyc_status": "pending", "is_active": True},
        group_row=None,
    )
    pool = FakePool(conn)
    monkeypatch.setattr(group_service, "create_notification", AsyncMock())

    payload = GroupCreate(
        name="Trusted Circle",
        contribution_amount=100,
        frequency="monthly",
        max_members=5,
    )

    with pytest.raises(ValueError, match="Complete KYC approval before creating a circle."):
        await group_service.create_group(pool, "user-1", payload)


@pytest.mark.asyncio
async def test_create_group_requires_emergency_categories_when_seed_is_positive(monkeypatch):
    conn = FakeConnection(
        admin_row={"id": "user-1", "full_name": "Admin", "kyc_status": "approved", "is_active": True},
        group_row=None,
    )
    pool = FakePool(conn)
    monkeypatch.setattr(group_service, "create_notification", AsyncMock())

    payload = GroupCreate(
        name="Trusted Circle",
        contribution_amount=100,
        frequency="monthly",
        max_members=5,
        emergency_fund_seed=10,
    )

    with pytest.raises(ValueError, match="At least one emergency fund category is required"):
        await group_service.create_group(pool, "user-1", payload)


@pytest.mark.asyncio
async def test_create_group_normalizes_currency_categories_and_enrolls_admin_last(monkeypatch):
    group_id = uuid4()
    admin_id = uuid4()
    notification_mock = AsyncMock()
    monkeypatch.setattr(group_service, "create_notification", notification_mock)

    conn = FakeConnection(
        admin_row={
            "id": str(admin_id),
            "full_name": "Admin",
            "kyc_status": "approved",
            "is_active": True,
        },
        group_row={
            "id": group_id,
            "name": "Market Women Savings",
            "description": "Weekly market savings",
            "photo_path": None,
            "admin_id": admin_id,
            "contribution_amount": 50.0,
            "currency": "GHS",
            "frequency": "weekly",
            "max_members": 8,
            "max_invite_depth": 3,
            "emergency_fund_seed": 5.0,
            "emergency_fund_balance": 0.0,
            "emergency_fund_categories": ["Medical", "Funeral"],
            "emergency_approval_threshold": 0.67,
            "status": "forming",
            "current_round": 0,
            "payout_order_type": "join_order",
            "smart_contract_address": None,
            "invite_token": "invite-token",
            "invite_expires_at": None,
            "cycle_start_date": None,
            "cycle_end_date": None,
            "created_at": "2026-05-07T00:00:00Z",
            "updated_at": "2026-05-07T00:00:00Z",
        },
    )
    pool = FakePool(conn)

    payload = GroupCreate(
        name="Market Women Savings",
        description="Weekly market savings",
        contribution_amount=50,
        currency=" ghs ",
        frequency="weekly",
        max_members=8,
        emergency_fund_seed=5,
        emergency_fund_categories=["Medical", " medical ", "Funeral", ""],
    )

    result = await group_service.create_group(pool, str(admin_id), payload)

    insert_group_query, insert_group_args = conn.fetchrow_calls[1]
    assert "INSERT INTO groups" in insert_group_query
    assert insert_group_args[6] == "GHS"
    assert insert_group_args[9] == ["Medical", "Funeral"]

    insert_member_query, insert_member_args = conn.execute_calls[0]
    assert "INSERT INTO group_members" in insert_member_query
    assert insert_member_args[0] == group_id
    assert insert_member_args[1] == str(admin_id)
    assert insert_member_args[2] == payload.max_members

    notification_mock.assert_awaited_once()
    assert result["currency"] == "GHS"


def test_group_response_includes_currency():
    assert "currency" in GroupResponse.model_fields


@pytest.mark.asyncio
async def test_start_group_cycle_requires_full_active_roster(monkeypatch):
    group_id = str(uuid4())
    admin_id = str(uuid4())
    monkeypatch.setattr(group_service, "create_notification", AsyncMock())

    conn = FakeConnection(
        admin_row=None,
        group_row={
            "id": group_id,
            "name": "Trusted Circle",
            "admin_id": admin_id,
            "status": "forming",
            "max_members": 5,
            "payout_order_type": "join_order",
            "emergency_fund_seed": 5,
            "emergency_fund_balance": 0,
        },
        fetchval_map={
            ("status = 'pending_approval'", (group_id,)): 0,
        },
        fetch_map={
            "FROM group_members gm": [
                {"user_id": str(uuid4()), "join_date": "2026-05-01T00:00:00Z", "payout_position": 1, "trust_score": 60},
                {"user_id": admin_id, "join_date": "2026-05-02T00:00:00Z", "payout_position": 5, "trust_score": 50},
            ],
        },
    )

    with pytest.raises(ValueError, match="All member slots must be filled"):
        await group_service.start_group_cycle(FakePool(conn), group_id, admin_id)


@pytest.mark.asyncio
async def test_start_group_cycle_reorders_trust_score_and_activates_group(monkeypatch):
    group_id = str(uuid4())
    admin_id = str(uuid4())
    member_a = str(uuid4())
    member_b = str(uuid4())
    notification_mock = AsyncMock()
    monkeypatch.setattr(group_service, "create_notification", notification_mock)

    conn = FakeConnection(
        admin_row=None,
        group_row={
            "id": group_id,
            "name": "Trusted Circle",
            "admin_id": admin_id,
            "status": "forming",
            "max_members": 3,
            "payout_order_type": "trust_score",
            "emergency_fund_seed": 5,
            "emergency_fund_balance": 0,
        },
        fetchval_map={
            ("status = 'pending_approval'", (group_id,)): 0,
        },
        fetch_map={
            "FROM group_members gm": [
                {"user_id": member_a, "join_date": "2026-05-01T00:00:00Z", "payout_position": 1, "trust_score": 55},
                {"user_id": member_b, "join_date": "2026-05-03T00:00:00Z", "payout_position": 2, "trust_score": 90},
                {"user_id": admin_id, "join_date": "2026-05-02T00:00:00Z", "payout_position": 3, "trust_score": 99},
            ],
        },
        update_group_row={
            "id": group_id,
            "name": "Trusted Circle",
            "description": None,
            "photo_path": None,
            "admin_id": admin_id,
            "contribution_amount": 50.0,
            "currency": "GHS",
            "frequency": "monthly",
            "max_members": 3,
            "max_invite_depth": 3,
            "emergency_fund_seed": 5.0,
            "emergency_fund_balance": 0.0,
            "emergency_fund_categories": ["Medical"],
            "emergency_approval_threshold": 0.67,
            "status": "active",
            "current_round": 1,
            "payout_order_type": "trust_score",
            "smart_contract_address": None,
            "invite_token": "invite-token",
            "invite_expires_at": None,
            "cycle_start_date": "2026-05-07T00:00:00Z",
            "cycle_end_date": None,
            "created_at": "2026-05-01T00:00:00Z",
            "updated_at": "2026-05-07T00:00:00Z",
        },
    )

    result = await group_service.start_group_cycle(FakePool(conn), group_id, admin_id)

    reorder_calls = [
        call for call in conn.execute_calls
        if "UPDATE group_members" in call[0]
    ]
    assert reorder_calls[0][1] == (1, group_id, member_b)
    assert reorder_calls[1][1] == (2, group_id, member_a)
    assert reorder_calls[2][1] == (3, group_id, admin_id)
    notification_mock.assert_awaited_once()
    assert result["status"] == "active"
    assert result["current_round"] == 1


@pytest.mark.asyncio
async def test_update_group_is_blocked_after_cycle_start():
    group_id = str(uuid4())
    admin_id = str(uuid4())
    conn = FakeConnection(
        admin_row=None,
        group_row=None,
        fetchval_map={
            ("SELECT 1 FROM groups WHERE id = $1", (group_id,)): 1,
            ("SELECT 1 FROM groups WHERE id = $1 AND admin_id = $2", (group_id, admin_id)): 1,
        },
    )

    with pytest.raises(PermissionError, match="before the cycle starts"):
        await group_service.update_group(
            FakePool(conn),
            group_id,
            admin_id,
            GroupUpdate(name="Updated name"),
        )


@pytest.mark.asyncio
async def test_request_group_close_requires_admin():
    group_id = str(uuid4())
    admin_id = str(uuid4())
    conn = FakeConnection(
        admin_row=None,
        group_row={
            "id": group_id,
            "name": "Trusted Circle",
            "admin_id": admin_id,
            "status": "active",
            "smart_contract_address": None,
        },
    )

    with pytest.raises(PermissionError, match="Only the group admin"):
        await group_service.request_group_close(FakePool(conn), group_id, str(uuid4()))


@pytest.mark.asyncio
async def test_request_group_close_returns_required_approvals_when_sync_disabled(monkeypatch):
    group_id = str(uuid4())
    admin_id = str(uuid4())
    conn = FakeConnection(
        admin_row=None,
        group_row={
            "id": group_id,
            "name": "Trusted Circle",
            "admin_id": admin_id,
            "status": "active",
            "smart_contract_address": None,
        },
        fetchval_map={
            ("user_id <> $2", (group_id, admin_id)): 3,
        },
    )
    monkeypatch.setattr(group_service.settings, "ENABLE_BLOCKCHAIN_SYNC", False)

    result = await group_service.request_group_close(FakePool(conn), group_id, admin_id)

    assert result["status"] == "close_requested"
    assert result["required_approvals"] == 2
