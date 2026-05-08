from decimal import Decimal
from types import SimpleNamespace

from app.tasks import gas_monitor


class FakeEth:
    def get_balance(self, address):
        if address.endswith("1111"):
            return 500000000000000000
        return 2000000000000000000


class FakeWeb3:
    eth = FakeEth()

    def from_wei(self, value, unit):
        return Decimal(value) / Decimal("1000000000000000000")


class FakeBlockchain:
    web3 = FakeWeb3()


def test_gas_monitor_flags_wallets_below_threshold(monkeypatch):
    monkeypatch.setattr(gas_monitor.settings, "GAS_ALERT_MIN_BALANCE_CELO", "1")
    monkeypatch.setattr(gas_monitor.settings, "PLATFORM_WALLET_ADDRESS", "0x1111111111111111111111111111111111111111")
    monkeypatch.setattr(gas_monitor.settings, "PLATFORM_WALLET_PRIVATE_KEY", None)
    monkeypatch.setattr(gas_monitor.settings, "GAS_FUNDER_PRIVATE_KEY", None)

    monitor = gas_monitor.GasMonitor(blockchain=FakeBlockchain())
    statuses = monitor.wallet_statuses()

    assert len(statuses) == 1
    assert statuses[0].label == "platform"
    assert statuses[0].balance_celo == Decimal("0.5")
    assert statuses[0].is_low is True
