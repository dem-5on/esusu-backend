from __future__ import annotations

import asyncio
import logging

from app.core.config import settings
from app.db.session import close_pool, get_pool
from app.services.blockchain_service import BlockchainService

logger = logging.getLogger(__name__)


async def close_due_rounds_once() -> int:
    if not settings.ENABLE_BLOCKCHAIN_SYNC:
        logger.info("[round-tasks] blockchain sync disabled; no on-chain rounds closed")
        return 0

    pool = await get_pool()
    service = BlockchainService(pool=pool)
    latest_timestamp = service.web3.eth.get_block("latest")["timestamp"]

    async with pool.acquire() as conn:
        groups = await conn.fetch(
            """
            SELECT id, smart_contract_address
            FROM groups
            WHERE status = 'active'
              AND smart_contract_address IS NOT NULL
            ORDER BY updated_at ASC
            """
        )

    closed = 0
    for group in groups:
        contract = service.susu_group(group["smart_contract_address"])
        try:
            deadline = contract.functions.currentRoundDeadline().call()
            if int(deadline) == 0 or int(deadline) > int(latest_timestamp):
                continue
            tx = service.close_round(group["smart_contract_address"])
            logger.info(
                "[round-tasks] closeRound submitted for group %s tx=%s",
                group["id"],
                tx.tx_hash,
            )
            closed += 1
        except Exception as exc:
            logger.warning("[round-tasks] failed closing group %s round: %s", group["id"], exc)

    return closed


async def run_forever() -> None:
    while True:
        try:
            closed = await close_due_rounds_once()
            logger.info("[round-tasks] closed %s due round(s)", closed)
        except Exception:
            logger.exception("[round-tasks] poll failed")
        await asyncio.sleep(settings.BLOCKCHAIN_POLL_INTERVAL_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(run_forever())
    finally:
        asyncio.run(close_pool())


if __name__ == "__main__":
    main()
