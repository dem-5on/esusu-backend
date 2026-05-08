from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Iterable

from asyncpg import Pool
from web3 import Web3

from app.core.config import settings
from app.db.session import close_pool, get_pool
from app.services.blockchain_service import BlockchainService
from app.services import reputation_service

logger = logging.getLogger(__name__)

LISTENER_NAME = "celo_contract_events"
TOKEN_DECIMALS = Decimal("1000000000000000000")
MONEY_QUANT = Decimal("0.01")

SUSU_GROUP_EVENTS = (
    "ContributionReceived",
    "RoundClosed",
    "DefaulterFlagged",
    "GuarantorDeducted",
    "DefaulterCleared",
    "PayoutHeld",
    "HeldPayoutReleased",
    "PayoutReleased",
    "EmergencyRequestCreated",
    "EmergencyVoteCast",
    "EmergencyRequestApproved",
    "EmergencyRequestRejected",
    "EmergencyFundDisbursed",
    "SwapExecuted",
    "CyclePaused",
    "CycleResumed",
    "RoundDeadlineExtended",
    "MemberRemoved",
    "CycleComplete",
    "CycleRestarted",
    "GroupClosed",
    "GroupCloseRequested",
    "GroupCloseApprovalCast",
    "RoundContributionRefunded",
)


@dataclass(frozen=True)
class DecodedEvent:
    name: str
    address: str
    args: dict[str, Any]
    tx_hash: str
    log_index: int
    block_number: int


def _money_from_units(value: int | str | Decimal) -> Decimal:
    return (Decimal(str(value)) / TOKEN_DECIMALS).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _timestamp(value: int | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromtimestamp(int(value), tz=timezone.utc)


def _jsonable(value: Any) -> Any:
    if isinstance(value, bytes):
        return "0x" + value.hex()
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, Decimal):
        return str(value)
    return value


def _address(value: str) -> str:
    return Web3.to_checksum_address(value)


class BlockchainEventListener:
    def __init__(
        self,
        *,
        pool: Pool,
        blockchain: BlockchainService | None = None,
    ):
        self.pool = pool
        self.blockchain = blockchain or BlockchainService(pool=pool)
        self.web3 = self.blockchain.web3

    async def run_forever(self) -> None:
        if not settings.ENABLE_BLOCKCHAIN_SYNC:
            raise RuntimeError("ENABLE_BLOCKCHAIN_SYNC must be true before running the blockchain listener.")

        while True:
            try:
                processed = await self.poll_once()
                logger.info("[blockchain-listener] processed %s event(s)", processed)
            except Exception:
                logger.exception("[blockchain-listener] poll failed")
            await asyncio.sleep(settings.BLOCKCHAIN_POLL_INTERVAL_SECONDS)

    async def poll_once(self) -> int:
        latest_confirmed = self.web3.eth.block_number - settings.BLOCKCHAIN_CONFIRMATIONS
        if latest_confirmed < 0:
            return 0

        from_block = await self._next_from_block(latest_confirmed)
        if from_block > latest_confirmed:
            return 0

        to_block = min(from_block + settings.BLOCKCHAIN_MAX_BLOCK_RANGE - 1, latest_confirmed)
        events = await self._load_events(from_block, to_block)
        processed = 0
        for event in sorted(events, key=lambda item: (item.block_number, item.log_index)):
            if await self._process_event(event):
                processed += 1

        await self._set_cursor(to_block)
        return processed

    async def _next_from_block(self, latest_confirmed: int) -> int:
        async with self.pool.acquire() as conn:
            last_block = await conn.fetchval(
                "SELECT last_processed_block FROM blockchain_event_cursors WHERE listener_name = $1",
                LISTENER_NAME,
            )
            if last_block is not None:
                return int(last_block) + 1

            start_block = settings.BLOCKCHAIN_START_BLOCK
            if start_block is None:
                start_block = latest_confirmed
            await conn.execute(
                """
                INSERT INTO blockchain_event_cursors (listener_name, last_processed_block)
                VALUES ($1, $2)
                ON CONFLICT (listener_name) DO NOTHING
                """,
                LISTENER_NAME,
                max(int(start_block) - 1, 0),
            )
            return int(start_block)

    async def _set_cursor(self, block_number: int) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO blockchain_event_cursors (listener_name, last_processed_block)
                VALUES ($1, $2)
                ON CONFLICT (listener_name) DO UPDATE
                SET last_processed_block = GREATEST(blockchain_event_cursors.last_processed_block, EXCLUDED.last_processed_block),
                    updated_at = NOW()
                """,
                LISTENER_NAME,
                block_number,
            )

    async def _group_addresses(self) -> list[str]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT smart_contract_address
                FROM groups
                WHERE smart_contract_address IS NOT NULL
                """
            )
        return [_address(row["smart_contract_address"]) for row in rows]

    async def _load_events(self, from_block: int, to_block: int) -> list[DecodedEvent]:
        events: list[DecodedEvent] = []

        if settings.GROUP_FACTORY_CONTRACT_ADDRESS:
            factory = self.blockchain.group_factory()
            events.extend(self._decode_contract_events(factory, ("GroupCreated",), from_block, to_block))

        for address in await self._group_addresses():
            group = self.blockchain.susu_group(address)
            events.extend(self._decode_contract_events(group, SUSU_GROUP_EVENTS, from_block, to_block))

        return events

    def _decode_contract_events(
        self,
        contract,
        event_names: Iterable[str],
        from_block: int,
        to_block: int,
    ) -> list[DecodedEvent]:
        decoded: list[DecodedEvent] = []
        for event_name in event_names:
            event_factory = getattr(contract.events, event_name)
            try:
                logs = event_factory().get_logs(from_block=from_block, to_block=to_block)
            except Exception as exc:
                logger.warning("[blockchain-listener] failed loading %s logs: %s", event_name, exc)
                continue
            for log in logs:
                decoded.append(
                    DecodedEvent(
                        name=event_name,
                        address=_address(log["address"]),
                        args=dict(log["args"]),
                        tx_hash=log["transactionHash"].hex(),
                        log_index=int(log["logIndex"]),
                        block_number=int(log["blockNumber"]),
                    )
                )
        return decoded

    async def _process_event(self, event: DecodedEvent) -> bool:
        payload = _jsonable(event.args)
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                inserted = await conn.fetchval(
                    """
                    INSERT INTO blockchain_events (
                        contract_address, event_name, tx_hash, log_index, block_number, payload
                    )
                    VALUES ($1, $2, $3, $4, $5, $6::jsonb)
                    ON CONFLICT (tx_hash, log_index) DO NOTHING
                    RETURNING id
                    """,
                    event.address,
                    event.name,
                    event.tx_hash,
                    event.log_index,
                    event.block_number,
                    json.dumps(payload),
                )
                if not inserted:
                    return False
                await self._apply_event(conn, event)
                return True

    async def _apply_event(self, conn, event: DecodedEvent) -> None:
        if event.name == "GroupCreated":
            await self._handle_group_created(conn, event)
            return

        group = await self._group_by_contract(conn, event.address)
        if not group:
            logger.warning("[blockchain-listener] ignoring %s for unknown group contract %s", event.name, event.address)
            return

        handlers = {
            "ContributionReceived": self._handle_contribution_received,
            "RoundClosed": self._handle_round_closed,
            "DefaulterFlagged": self._handle_defaulter_flagged,
            "GuarantorDeducted": self._handle_guarantor_deducted,
            "DefaulterCleared": self._handle_defaulter_cleared,
            "PayoutHeld": self._handle_payout_held,
            "HeldPayoutReleased": self._handle_held_payout_released,
            "PayoutReleased": self._handle_payout_released,
            "EmergencyRequestCreated": self._handle_emergency_request_created,
            "EmergencyVoteCast": self._handle_emergency_vote_cast,
            "EmergencyRequestApproved": self._handle_emergency_request_approved,
            "EmergencyRequestRejected": self._handle_emergency_request_rejected,
            "EmergencyFundDisbursed": self._handle_emergency_fund_disbursed,
            "SwapExecuted": self._handle_swap_executed,
            "CyclePaused": self._handle_cycle_paused,
            "CycleResumed": self._handle_cycle_resumed,
            "RoundDeadlineExtended": self._handle_round_deadline_extended,
            "MemberRemoved": self._handle_member_removed,
            "CycleComplete": self._handle_cycle_complete,
            "CycleRestarted": self._handle_cycle_restarted,
            "GroupClosed": self._handle_group_closed,
            "GroupCloseRequested": self._handle_noop,
            "GroupCloseApprovalCast": self._handle_noop,
            "RoundContributionRefunded": self._handle_round_contribution_refunded,
        }
        handler = handlers.get(event.name)
        if handler:
            await handler(conn, group, event)

    async def _group_by_contract(self, conn, contract_address: str) -> dict | None:
        row = await conn.fetchrow(
            """
            SELECT *
            FROM groups
            WHERE LOWER(smart_contract_address) = LOWER($1)
            """,
            contract_address,
        )
        return dict(row) if row else None

    async def _user_by_wallet(self, conn, wallet_address: str) -> dict | None:
        row = await conn.fetchrow(
            """
            SELECT id, full_name, celo_wallet_address
            FROM users
            WHERE LOWER(celo_wallet_address) = LOWER($1)
            """,
            wallet_address,
        )
        return dict(row) if row else None

    async def _handle_noop(self, conn, group: dict, event: DecodedEvent) -> None:
        return None

    async def _handle_group_created(self, conn, event: DecodedEvent) -> None:
        # groupId is the keccak hash of the database UUID, so it is not reversible.
        # The synchronous group creation flow stores the contract address directly.
        logger.info("[blockchain-listener] observed GroupCreated at %s", event.args["groupContract"])

    async def _handle_contribution_received(self, conn, group: dict, event: DecodedEvent) -> None:
        member = await self._user_by_wallet(conn, event.args["memberAddress"])
        if not member:
            logger.warning("[blockchain-listener] contribution from unknown wallet %s", event.args["memberAddress"])
            return

        amount = _money_from_units(event.args["amount"])
        paid_at = _timestamp(event.args.get("timestamp"))
        await conn.execute(
            """
            INSERT INTO contributions (
                group_id, member_id, round_number, amount, platform_fee,
                status, due_date, paid_at, celo_tx_hash
            )
            VALUES ($1, $2, $3, $4, 0, 'confirmed', $5, $5, $6)
            ON CONFLICT (group_id, member_id, round_number) DO UPDATE
            SET status = 'confirmed',
                amount = EXCLUDED.amount,
                paid_at = COALESCE(contributions.paid_at, EXCLUDED.paid_at),
                celo_tx_hash = COALESCE(contributions.celo_tx_hash, EXCLUDED.celo_tx_hash)
            """,
            group["id"],
            member["id"],
            int(event.args["roundNumber"]),
            amount,
            paid_at,
            event.tx_hash,
        )

    async def _handle_round_closed(self, conn, group: dict, event: DecodedEvent) -> None:
        round_number = int(event.args["roundNumber"])
        next_round = round_number + 1
        await conn.execute(
            """
            UPDATE groups
            SET current_round = GREATEST(current_round, $2),
                updated_at = NOW()
            WHERE id = $1 AND status = 'active'
            """,
            group["id"],
            next_round,
        )

    async def _handle_defaulter_flagged(self, conn, group: dict, event: DecodedEvent) -> None:
        defaulter = await self._user_by_wallet(conn, event.args["defaulterAddress"])
        guarantor = await self._user_by_wallet(conn, event.args["guarantorAddress"])
        if not defaulter:
            return
        debt_amount = _money_from_units(event.args["debtAmount"])
        await conn.execute(
            """
            UPDATE group_members
            SET status = 'defaulted'
            WHERE group_id = $1 AND user_id = $2
            """,
            group["id"],
            defaulter["id"],
        )
        if guarantor:
            await conn.execute(
                """
                INSERT INTO guarantor_debts (
                    group_id, guarantor_id, defaulter_id,
                    original_amount, remaining_amount, status
                )
                VALUES ($1, $2, $3, $4, $4, 'outstanding')
                """,
                group["id"],
                guarantor["id"],
                defaulter["id"],
                debt_amount,
            )
            await reputation_service.apply_default_reputation(
                conn,
                group_id=str(group["id"]),
                defaulter_id=str(defaulter["id"]),
                guarantor_id=str(guarantor["id"]),
            )

    async def _handle_guarantor_deducted(self, conn, group: dict, event: DecodedEvent) -> None:
        guarantor = await self._user_by_wallet(conn, event.args["guarantorAddress"])
        defaulter = await self._user_by_wallet(conn, event.args["defaulterAddress"])
        if not guarantor or not defaulter:
            return
        amount = _money_from_units(event.args["amountDeducted"])
        remaining = _money_from_units(event.args["remainingDebt"])
        await conn.execute(
            """
            UPDATE guarantor_debts
            SET amount_recovered = amount_recovered + $4,
                remaining_amount = GREATEST(remaining_amount - $4, 0),
                status = CASE WHEN $5 = 0 THEN 'recovered' ELSE status END,
                updated_at = NOW()
            WHERE id = (
                SELECT id
                FROM guarantor_debts
                WHERE group_id = $1
                  AND guarantor_id = $2
                  AND defaulter_id = $3
                  AND status = 'outstanding'
                ORDER BY created_at ASC
                LIMIT 1
            )
            """,
            group["id"],
            guarantor["id"],
            defaulter["id"],
            amount,
            remaining,
        )

    async def _handle_defaulter_cleared(self, conn, group: dict, event: DecodedEvent) -> None:
        member = await self._user_by_wallet(conn, event.args["memberAddress"])
        if not member:
            return
        penalty = _money_from_units(event.args["penaltyAmount"])
        fund_balance = _money_from_units(event.args["emergencyFundBalance"])
        await conn.execute(
            """
            UPDATE group_members
            SET status = 'active'
            WHERE group_id = $1 AND user_id = $2
            """,
            group["id"],
            member["id"],
        )
        await conn.execute(
            """
            UPDATE groups
            SET emergency_fund_balance = $2,
                updated_at = NOW()
            WHERE id = $1
            """,
            group["id"],
            fund_balance,
        )
        logger.info("[blockchain-listener] defaulter cleared with penalty %s", penalty)

    async def _handle_payout_held(self, conn, group: dict, event: DecodedEvent) -> None:
        recipient = await self._user_by_wallet(conn, event.args["recipientAddress"])
        if not recipient:
            return
        await conn.execute(
            """
            UPDATE payouts
            SET status = 'held',
                celo_tx_hash = COALESCE(celo_tx_hash, $4)
            WHERE group_id = $1 AND recipient_id = $2 AND round_number = $3
            """,
            group["id"],
            recipient["id"],
            int(event.args["roundNumber"]),
            event.tx_hash,
        )

    async def _handle_held_payout_released(self, conn, group: dict, event: DecodedEvent) -> None:
        defaulter = await self._user_by_wallet(conn, event.args["defaulterAddress"])
        guarantor = await self._user_by_wallet(conn, event.args["guarantorAddress"])
        if not defaulter or not guarantor:
            return
        await conn.execute(
            """
            UPDATE payouts
            SET recipient_id = $3,
                status = 'delivered',
                delivered_at = NOW(),
                celo_tx_hash = COALESCE(celo_tx_hash, $4)
            WHERE group_id = $1 AND recipient_id = $2 AND status = 'held'
            """,
            group["id"],
            defaulter["id"],
            guarantor["id"],
            event.tx_hash,
        )

    async def _handle_payout_released(self, conn, group: dict, event: DecodedEvent) -> None:
        recipient = await self._user_by_wallet(conn, event.args["recipientAddress"])
        if not recipient:
            logger.warning("[blockchain-listener] payout recipient wallet unknown: %s", event.args["recipientAddress"])
            return
        await conn.execute(
            """
            INSERT INTO payouts (
                group_id, recipient_id, round_number,
                gross_amount, platform_fee_collected,
                guarantor_deduction, emergency_deduction, net_amount,
                celo_tx_hash, status, released_at, delivered_at
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'delivered', NOW(), NOW())
            ON CONFLICT (group_id, round_number) DO UPDATE
            SET recipient_id = EXCLUDED.recipient_id,
                gross_amount = EXCLUDED.gross_amount,
                platform_fee_collected = EXCLUDED.platform_fee_collected,
                guarantor_deduction = EXCLUDED.guarantor_deduction,
                emergency_deduction = EXCLUDED.emergency_deduction,
                net_amount = EXCLUDED.net_amount,
                celo_tx_hash = COALESCE(payouts.celo_tx_hash, EXCLUDED.celo_tx_hash),
                status = EXCLUDED.status,
                released_at = COALESCE(payouts.released_at, EXCLUDED.released_at),
                delivered_at = COALESCE(payouts.delivered_at, EXCLUDED.delivered_at)
            """,
            group["id"],
            recipient["id"],
            int(event.args["roundNumber"]),
            _money_from_units(event.args["grossAmount"]),
            _money_from_units(event.args["platformFee"]),
            _money_from_units(event.args["guarantorDeduction"]),
            _money_from_units(event.args["emergencyDeduction"]),
            _money_from_units(event.args["netAmount"]),
            event.tx_hash,
        )
        await conn.execute(
            """
            UPDATE group_members
            SET has_received_payout = true,
                payout_received_at = COALESCE(payout_received_at, NOW())
            WHERE group_id = $1 AND user_id = $2
            """,
            group["id"],
            recipient["id"],
        )

    async def _handle_emergency_request_created(self, conn, group: dict, event: DecodedEvent) -> None:
        requester = await self._user_by_wallet(conn, event.args["requesterAddress"])
        if not requester:
            return
        await conn.execute(
            """
            UPDATE emergency_fund_requests
            SET on_chain_request_id = $3,
                celo_tx_hash = COALESCE(celo_tx_hash, $4)
            WHERE id = (
                SELECT id
                FROM emergency_fund_requests
                WHERE group_id = $1
                  AND requester_id = $2
                  AND status = 'pending'
                  AND on_chain_request_id IS NULL
                ORDER BY created_at DESC
                LIMIT 1
            )
            """,
            group["id"],
            requester["id"],
            int(event.args["requestId"]),
            event.tx_hash,
        )

    async def _handle_emergency_vote_cast(self, conn, group: dict, event: DecodedEvent) -> None:
        voter = await self._user_by_wallet(conn, event.args["voterAddress"])
        if not voter:
            return
        request = await conn.fetchrow(
            """
            SELECT id
            FROM emergency_fund_requests
            WHERE group_id = $1 AND on_chain_request_id = $2
            """,
            group["id"],
            int(event.args["requestId"]),
        )
        if not request:
            return
        await conn.execute(
            """
            INSERT INTO emergency_fund_votes (request_id, voter_id, vote)
            VALUES ($1, $2, $3)
            ON CONFLICT (request_id, voter_id) DO NOTHING
            """,
            request["id"],
            voter["id"],
            "approve" if event.args["vote"] else "reject",
        )
        await conn.execute(
            """
            UPDATE emergency_fund_requests
            SET votes_received = $3,
                rejection_votes = $4
            WHERE id = $1 AND group_id = $2
            """,
            request["id"],
            group["id"],
            int(event.args["approvalCount"]),
            int(event.args["rejectionCount"]),
        )

    async def _handle_emergency_request_approved(self, conn, group: dict, event: DecodedEvent) -> None:
        await conn.execute(
            """
            UPDATE emergency_fund_requests
            SET status = 'approved',
                votes_received = $3,
                resolved_at = COALESCE(resolved_at, NOW())
            WHERE group_id = $1 AND on_chain_request_id = $2
            """,
            group["id"],
            int(event.args["requestId"]),
            int(event.args["approvalCount"]),
        )

    async def _handle_emergency_request_rejected(self, conn, group: dict, event: DecodedEvent) -> None:
        await conn.execute(
            """
            UPDATE emergency_fund_requests
            SET status = 'rejected',
                resolved_at = COALESCE(resolved_at, NOW())
            WHERE group_id = $1 AND on_chain_request_id = $2
            """,
            group["id"],
            int(event.args["requestId"]),
        )

    async def _handle_emergency_fund_disbursed(self, conn, group: dict, event: DecodedEvent) -> None:
        recipient = await self._user_by_wallet(conn, event.args["recipientAddress"])
        if not recipient:
            return
        amount = _money_from_units(event.args["amount"])
        new_balance = _money_from_units(event.args["newFundBalance"])
        await conn.execute(
            """
            UPDATE emergency_fund_requests
            SET status = 'approved',
                resolved_at = COALESCE(resolved_at, NOW())
            WHERE group_id = $1 AND on_chain_request_id = $2
            """,
            group["id"],
            int(event.args["requestId"]),
        )
        await conn.execute(
            """
            UPDATE group_members
            SET emergency_advance = emergency_advance + $3
            WHERE group_id = $1 AND user_id = $2
            """,
            group["id"],
            recipient["id"],
            amount,
        )
        await conn.execute(
            """
            UPDATE groups
            SET emergency_fund_balance = $2,
                updated_at = NOW()
            WHERE id = $1
            """,
            group["id"],
            new_balance,
        )

    async def _handle_swap_executed(self, conn, group: dict, event: DecodedEvent) -> None:
        user_a = await self._user_by_wallet(conn, event.args["addressA"])
        user_b = await self._user_by_wallet(conn, event.args["addressB"])
        if not user_a or not user_b:
            return
        await conn.execute(
            """
            UPDATE group_members
            SET payout_position = CASE
                WHEN user_id = $2 THEN $3
                WHEN user_id = $4 THEN $5
                ELSE payout_position
            END
            WHERE group_id = $1 AND user_id IN ($2, $4)
            """,
            group["id"],
            user_a["id"],
            int(event.args["newPositionA"]),
            user_b["id"],
            int(event.args["newPositionB"]),
        )

    async def _handle_cycle_paused(self, conn, group: dict, event: DecodedEvent) -> None:
        await conn.execute("UPDATE groups SET status = 'paused', updated_at = NOW() WHERE id = $1", group["id"])

    async def _handle_cycle_resumed(self, conn, group: dict, event: DecodedEvent) -> None:
        await conn.execute("UPDATE groups SET status = 'active', updated_at = NOW() WHERE id = $1", group["id"])

    async def _handle_round_deadline_extended(self, conn, group: dict, event: DecodedEvent) -> None:
        logger.info(
            "[blockchain-listener] round %s deadline extended for group %s to %s",
            event.args["roundNumber"],
            group["id"],
            event.args["newDeadline"],
        )

    async def _handle_member_removed(self, conn, group: dict, event: DecodedEvent) -> None:
        member = await self._user_by_wallet(conn, event.args["memberAddress"])
        if not member:
            return
        await conn.execute(
            """
            UPDATE group_members
            SET status = 'removed'
            WHERE group_id = $1 AND user_id = $2
            """,
            group["id"],
            member["id"],
        )

    async def _handle_cycle_complete(self, conn, group: dict, event: DecodedEvent) -> None:
        await reputation_service.apply_cycle_completion_reputation(conn, str(group["id"]))

    async def _handle_cycle_restarted(self, conn, group: dict, event: DecodedEvent) -> None:
        await conn.execute(
            """
            UPDATE groups
            SET status = 'active',
                current_round = 1,
                cycle_start_date = NOW(),
                updated_at = NOW()
            WHERE id = $1
            """,
            group["id"],
        )
        await conn.execute(
            """
            UPDATE group_members
            SET has_received_payout = false,
                payout_received_at = NULL
            WHERE group_id = $1
            """,
            group["id"],
        )

    async def _handle_group_closed(self, conn, group: dict, event: DecodedEvent) -> None:
        await conn.execute(
            """
            UPDATE groups
            SET status = 'closed',
                emergency_fund_balance = 0,
                cycle_end_date = COALESCE(cycle_end_date, NOW()),
                updated_at = NOW()
            WHERE id = $1
            """,
            group["id"],
        )

    async def _handle_round_contribution_refunded(self, conn, group: dict, event: DecodedEvent) -> None:
        member = await self._user_by_wallet(conn, event.args["memberAddress"])
        if not member:
            return
        await conn.execute(
            """
            UPDATE contributions
            SET status = 'refunded',
                celo_tx_hash = COALESCE(celo_tx_hash, $4)
            WHERE group_id = $1 AND member_id = $2 AND round_number = $3
            """,
            group["id"],
            member["id"],
            int(event.args["roundNumber"]),
            event.tx_hash,
        )


async def run_once() -> int:
    pool = await get_pool()
    listener = BlockchainEventListener(pool=pool)
    return await listener.poll_once()


async def run_forever() -> None:
    pool = await get_pool()
    listener = BlockchainEventListener(pool=pool)
    await listener.run_forever()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(run_forever())
    finally:
        asyncio.run(close_pool())


if __name__ == "__main__":
    main()
