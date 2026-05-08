from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from decimal import Decimal

from eth_account import Account
from web3 import Web3

from app.core.config import settings
from app.db.session import close_pool, get_pool
from app.services.blockchain_service import BlockchainService
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WalletGasStatus:
    label: str
    address: str
    balance_celo: Decimal
    threshold_celo: Decimal

    @property
    def is_low(self) -> bool:
        return self.balance_celo < self.threshold_celo


def _recipient_user_ids() -> list[str]:
    return [
        user_id.strip()
        for user_id in settings.GAS_ALERT_RECIPIENT_USER_IDS.split(",")
        if user_id.strip()
    ]


def _address_from_key(private_key: str | None) -> str | None:
    if not private_key:
        return None
    return Account.from_key(private_key).address


class GasMonitor:
    def __init__(self, *, blockchain: BlockchainService | None = None):
        self.blockchain = blockchain or BlockchainService()
        self.web3 = self.blockchain.web3

    def wallet_statuses(self) -> list[WalletGasStatus]:
        threshold = Decimal(settings.GAS_ALERT_MIN_BALANCE_CELO)
        platform_address = settings.PLATFORM_WALLET_ADDRESS or _address_from_key(settings.PLATFORM_WALLET_PRIVATE_KEY)
        gas_funder_address = _address_from_key(settings.GAS_FUNDER_PRIVATE_KEY) or platform_address

        candidates = [
            ("platform", platform_address),
            ("gas_funder", gas_funder_address),
        ]
        seen: set[str] = set()
        statuses: list[WalletGasStatus] = []
        for label, address in candidates:
            if not address:
                logger.warning("[gas-monitor] %s wallet address is not configured", label)
                continue
            checksum = Web3.to_checksum_address(address)
            if checksum.lower() in seen:
                continue
            seen.add(checksum.lower())
            balance_wei = self.web3.eth.get_balance(checksum)
            balance_celo = Decimal(str(self.web3.from_wei(balance_wei, "ether")))
            statuses.append(
                WalletGasStatus(
                    label=label,
                    address=checksum,
                    balance_celo=balance_celo,
                    threshold_celo=threshold,
                )
            )
        return statuses

    async def check_once(self) -> list[WalletGasStatus]:
        statuses = self.wallet_statuses()
        low_statuses = [status for status in statuses if status.is_low]
        for status in statuses:
            logger.info(
                "[gas-monitor] %s wallet %s balance=%s CELO threshold=%s",
                status.label,
                status.address,
                status.balance_celo,
                status.threshold_celo,
            )

        if low_statuses:
            await self._send_alerts(low_statuses)
        return low_statuses

    async def _send_alerts(self, low_statuses: list[WalletGasStatus]) -> None:
        recipients = _recipient_user_ids()
        if not recipients:
            logger.warning("[gas-monitor] low gas balance detected but GAS_ALERT_RECIPIENT_USER_IDS is empty")
            return

        pool = await get_pool()
        message = "; ".join(
            f"{status.label} {status.address} has {status.balance_celo} CELO"
            for status in low_statuses
        )
        for user_id in recipients:
            try:
                await create_notification(
                    pool=pool,
                    user_id=user_id,
                    type="gas_wallet_low",
                    title="Gas wallet balance low",
                    message=f"{message}. Top up before user transactions fail.",
                    metadata={
                        "wallets": [
                            {
                                "label": status.label,
                                "address": status.address,
                                "balance_celo": str(status.balance_celo),
                                "threshold_celo": str(status.threshold_celo),
                            }
                            for status in low_statuses
                        ]
                    },
                )
            except Exception:
                logger.exception("[gas-monitor] failed sending alert to user %s", user_id)


async def run_once() -> list[WalletGasStatus]:
    monitor = GasMonitor()
    return await monitor.check_once()


async def run_forever() -> None:
    if not settings.ENABLE_BLOCKCHAIN_SYNC:
        raise RuntimeError("ENABLE_BLOCKCHAIN_SYNC must be true before running the gas monitor.")

    monitor = GasMonitor()
    while True:
        try:
            await monitor.check_once()
        except Exception:
            logger.exception("[gas-monitor] check failed")
        await asyncio.sleep(settings.GAS_MONITOR_INTERVAL_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(run_forever())
    finally:
        asyncio.run(close_pool())


if __name__ == "__main__":
    main()
