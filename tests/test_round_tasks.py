from types import SimpleNamespace

import pytest

from app.tasks import round_tasks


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


class FakeConn:
    async def fetch(self, query: str):
        return [
            {"id": "group-1", "smart_contract_address": "0x1111111111111111111111111111111111111111"},
            {"id": "group-2", "smart_contract_address": "0x2222222222222222222222222222222222222222"},
        ]


class FakeDeadlineCall:
    def __init__(self, deadline):
        self.deadline = deadline

    def call(self):
        return self.deadline


class FakeFunctions:
    def __init__(self, deadline):
        self.deadline = deadline

    def currentRoundDeadline(self):
        return FakeDeadlineCall(self.deadline)


class FakeContract:
    def __init__(self, deadline):
        self.functions = FakeFunctions(deadline)


class FakeEth:
    def __init__(self):
        self.block = {"timestamp": 100}

    def get_block(self, value):
        return self.block


class FakeBlockchainService:
    def __init__(self, pool):
        self.web3 = SimpleNamespace(eth=FakeEth())
        self.closed = []

    def susu_group(self, address):
        if address.endswith("1111"):
            return FakeContract(90)
        return FakeContract(110)

    def close_round(self, address):
        self.closed.append(address)
        return SimpleNamespace(tx_hash="0xabc")


@pytest.mark.asyncio
async def test_close_due_rounds_once_closes_only_expired_rounds(monkeypatch):
    service = FakeBlockchainService(pool=None)

    monkeypatch.setattr(round_tasks.settings, "ENABLE_BLOCKCHAIN_SYNC", True)
    async def fake_get_pool():
        return FakePool(FakeConn())

    monkeypatch.setattr(round_tasks, "get_pool", fake_get_pool)
    monkeypatch.setattr(round_tasks, "BlockchainService", lambda pool: service)

    closed = await round_tasks.close_due_rounds_once()

    assert closed == 1
    assert service.closed == ["0x1111111111111111111111111111111111111111"]
