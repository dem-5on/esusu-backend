import math
from decimal import Decimal, ROUND_HALF_UP

from asyncpg import Pool

from app.core.config import settings
from app.services import blockchain_service


def _blockchain_enabled() -> bool:
    return bool(settings.ENABLE_BLOCKCHAIN_SYNC)


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _required_votes(active_count: int) -> int:
    return max(1, math.ceil(active_count * 2 / 3))


def _normalize_category(category: str) -> str:
    return category.strip().lower()


async def _require_group_member(conn, group_id: str, user_id: str) -> None:
    is_member = await conn.fetchval(
        "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2 AND status = 'active'",
        group_id,
        user_id,
    )
    if not is_member:
        raise PermissionError("You must be an active member of this group.")


async def get_emergency_fund_summary(pool: Pool, group_id: str, user_id: str) -> dict:
    async with pool.acquire() as conn:
        await _require_group_member(conn, group_id, user_id)
        group = await conn.fetchrow(
            """
            SELECT id, emergency_fund_seed, emergency_fund_balance, emergency_fund_categories
            FROM groups
            WHERE id = $1
            """,
            group_id,
        )
        if not group:
            raise ValueError("Group not found.")

        pending_requests = await conn.fetchval(
            """
            SELECT COUNT(*)
            FROM emergency_fund_requests
            WHERE group_id = $1 AND status = 'pending'
            """,
            group_id,
        )

    return {
        "group_id": group["id"],
        "emergency_fund_seed": _money(group["emergency_fund_seed"]),
        "emergency_fund_balance": _money(group["emergency_fund_balance"]),
        "emergency_fund_categories": group["emergency_fund_categories"] or [],
        "pending_requests": pending_requests or 0,
    }


async def create_emergency_fund_request(
    pool: Pool,
    group_id: str,
    requester_id: str,
    amount: Decimal,
    category: str,
    reason: str,
) -> dict:
    amount = _money(amount)

    async with pool.acquire() as conn:
        async with conn.transaction():
            await _require_group_member(conn, group_id, requester_id)
            group = await conn.fetchrow(
                """
                SELECT id, status, emergency_fund_balance, emergency_fund_categories,
                       smart_contract_address
                FROM groups
                WHERE id = $1
                FOR UPDATE
                """,
                group_id,
            )
            if not group:
                raise ValueError("Group not found.")
            if group["status"] != "active":
                raise ValueError("Emergency fund requests are only available for active groups.")

            allowed_categories = group["emergency_fund_categories"] or []
            if not allowed_categories:
                raise ValueError("This group has no emergency fund categories configured.")
            if _normalize_category(category) not in {_normalize_category(item) for item in allowed_categories}:
                raise ValueError("Invalid emergency fund category.")
            if amount > _money(group["emergency_fund_balance"]):
                raise ValueError("Insufficient emergency fund balance.")

            active_count = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM group_members
                WHERE group_id = $1 AND status = 'active'
                """,
                group_id,
            )
            votes_required = _required_votes(active_count or 0)

            request = await conn.fetchrow(
                """
                INSERT INTO emergency_fund_requests (
                    group_id, requester_id, amount, category, reason, votes_required
                )
                VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING *
                """,
                group_id,
                requester_id,
                amount,
                category,
                reason,
                votes_required,
            )

    if _blockchain_enabled():
        if not group["smart_contract_address"]:
            raise RuntimeError("Cannot create on-chain emergency request before the group contract address is stored.")
        service = blockchain_service.BlockchainService(pool=pool)
        tx = await service.create_emergency_request(
            requester_id,
            group["smart_contract_address"],
            service.amount_to_token_units(amount),
            category,
        )
        async with pool.acquire() as conn:
            request = await conn.fetchrow(
                """
                UPDATE emergency_fund_requests
                SET celo_tx_hash = $2,
                    on_chain_request_id = $3
                WHERE id = $1
                RETURNING *
                """,
                request["id"],
                tx.tx_hash,
                tx.event_id,
            )

    return await get_emergency_fund_request_by_id(pool, str(request["id"]))


async def list_group_emergency_fund_requests(pool: Pool, group_id: str, user_id: str) -> list[dict]:
    async with pool.acquire() as conn:
        await _require_group_member(conn, group_id, user_id)
        rows = await conn.fetch(
            """
            SELECT efr.*, u.full_name AS requester_name
            FROM emergency_fund_requests efr
            JOIN users u ON u.id = efr.requester_id
            WHERE efr.group_id = $1
            ORDER BY efr.created_at DESC
            """,
            group_id,
        )
    return [dict(row) for row in rows]


async def vote_on_emergency_fund_request(pool: Pool, request_id: str, voter_id: str, vote: str) -> dict:
    should_sync_vote = _blockchain_enabled()
    async with pool.acquire() as conn:
        async with conn.transaction():
            request = await conn.fetchrow(
                """
                SELECT efr.*, g.emergency_fund_balance, g.smart_contract_address
                FROM emergency_fund_requests efr
                JOIN groups g ON g.id = efr.group_id
                WHERE efr.id = $1
                FOR UPDATE
                """,
                request_id,
            )
            if not request:
                raise ValueError("Emergency fund request not found.")
            if request["status"] != "pending":
                raise ValueError("This emergency fund request has already been resolved.")

            await _require_group_member(conn, str(request["group_id"]), voter_id)
            if str(request["requester_id"]) == voter_id:
                raise ValueError("Requester cannot vote on their own emergency fund request.")

            existing_vote = await conn.fetchval(
                """
                SELECT 1
                FROM emergency_fund_votes
                WHERE request_id = $1 AND voter_id = $2
                """,
                request_id,
                voter_id,
            )
            if existing_vote:
                raise ValueError("You have already voted on this emergency fund request.")

            await conn.execute(
                """
                INSERT INTO emergency_fund_votes (request_id, voter_id, vote)
                VALUES ($1, $2, $3)
                """,
                request_id,
                voter_id,
                vote,
            )

            if vote == "approve":
                votes_received = (request["votes_received"] or 0) + 1
                rejection_votes = request["rejection_votes"] or 0
            else:
                votes_received = request["votes_received"] or 0
                rejection_votes = (request["rejection_votes"] or 0) + 1

            active_count = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM group_members
                WHERE group_id = $1 AND status = 'active'
                """,
                request["group_id"],
            )

            status = "pending"
            resolved_at = None
            if votes_received >= request["votes_required"]:
                if _money(request["amount"]) > _money(request["emergency_fund_balance"]):
                    raise ValueError("Insufficient emergency fund balance.")
                status = "approved"
                resolved_at = "NOW()"
                await conn.execute(
                    """
                    UPDATE groups
                    SET emergency_fund_balance = emergency_fund_balance - $2,
                        updated_at = NOW()
                    WHERE id = $1
                    """,
                    request["group_id"],
                    request["amount"],
                )
                await conn.execute(
                    """
                    UPDATE group_members
                    SET emergency_advance = emergency_advance + $3
                    WHERE group_id = $1 AND user_id = $2
                    """,
                    request["group_id"],
                    request["requester_id"],
                    request["amount"],
                )
            elif rejection_votes > (active_count or 0) - request["votes_required"]:
                status = "rejected"
                resolved_at = "NOW()"

            resolved_sql = ", resolved_at = NOW()" if resolved_at else ""
            updated_request = await conn.fetchrow(
                f"""
                UPDATE emergency_fund_requests
                SET votes_received = $2,
                    rejection_votes = $3,
                    status = $4
                    {resolved_sql}
                WHERE id = $1
                RETURNING *
                """,
                request_id,
                votes_received,
                rejection_votes,
                status,
            )

    if should_sync_vote:
        if not request["smart_contract_address"] or request["on_chain_request_id"] is None:
            raise RuntimeError("Cannot vote on-chain before the emergency request has an on-chain request ID.")
        service = blockchain_service.BlockchainService(pool=pool)
        await service.vote_on_emergency_request(
            voter_id,
            request["smart_contract_address"],
            int(request["on_chain_request_id"]),
            vote == "approve",
        )

    return await get_emergency_fund_request_by_id(pool, str(updated_request["id"]))


async def get_emergency_fund_request_by_id(pool: Pool, request_id: str) -> dict:
    async with pool.acquire() as conn:
        request = await conn.fetchrow(
            """
            SELECT efr.*, u.full_name AS requester_name
            FROM emergency_fund_requests efr
            JOIN users u ON u.id = efr.requester_id
            WHERE efr.id = $1
            """,
            request_id,
        )
    if not request:
        raise ValueError("Emergency fund request not found.")
    return dict(request)
