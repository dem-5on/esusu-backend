import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import blockchain_service, wallet_service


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


class WalletConn:
    def __init__(self, row):
        self.row = row
        self.execute_calls = []

    def transaction(self):
        return FakeTransaction()

    async def fetchrow(self, query: str, *args):
        return self.row

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return "UPDATE 1"


class MemorySecretStore:
    def __init__(self):
        self.keys = {}

    async def put_private_key(self, user_id: str, private_key: str) -> str:
        self.keys[user_id] = private_key
        return f"memory:{user_id}"

    async def get_private_key(self, user_id: str) -> str:
        return self.keys[user_id]


@pytest.mark.asyncio
async def test_ensure_user_wallet_generates_key_and_stores_only_address(monkeypatch):
    conn = WalletConn(row={"id": "user-1", "celo_wallet_address": None})
    store = MemorySecretStore()

    monkeypatch.setattr(
        wallet_service,
        "generate_celo_wallet",
        lambda: ("0x1111111111111111111111111111111111111111", "0xprivate"),
    )

    result = await wallet_service.ensure_user_wallet(FakePool(conn), "user-1", store)

    assert result.created is True
    assert result.address == "0x1111111111111111111111111111111111111111"
    assert store.keys == {"user-1": "0xprivate"}
    assert conn.execute_calls[0][1] == ("0x1111111111111111111111111111111111111111", "user-1")


@pytest.mark.asyncio
async def test_ensure_user_wallet_reuses_existing_address():
    conn = WalletConn(row={"id": "user-1", "celo_wallet_address": "0xabc"})
    store = MemorySecretStore()

    result = await wallet_service.ensure_user_wallet(FakePool(conn), "user-1", store)

    assert result.created is False
    assert result.address == "0xabc"
    assert store.keys == {}
    assert conn.execute_calls == []


def test_blockchain_helpers_encode_ids_categories_and_amounts():
    service = blockchain_service.BlockchainService()

    assert service.group_id_to_bytes32("group-1") == service.group_id_to_bytes32("group-1")
    assert service.category_to_bytes32(" Medical ") == service.category_to_bytes32("medical")
    assert service.amount_to_token_units("12.50") == 12_500_000_000_000_000_000
    assert blockchain_service.round_duration_seconds("weekly") == 7 * 24 * 60 * 60

    with pytest.raises(ValueError, match="Unsupported group frequency"):
        blockchain_service.round_duration_seconds("yearly")
