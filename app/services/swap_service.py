import logging

from asyncpg import Pool

from app.core.config import settings
from app.services import blockchain_service, wallet_service
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

VALID_GROUP_STATUSES = {"forming", "active"}


def _blockchain_enabled() -> bool:
    return bool(settings.ENABLE_BLOCKCHAIN_SYNC)


async def _require_group_member(conn, group_id: str, user_id: str) -> None:
    is_member = await conn.fetchval(
        "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2 AND status = 'active'",
        group_id,
        user_id,
    )
    if not is_member:
        raise PermissionError("You must be an active member of this group.")


def _target_wait_delta(requester_position: int, target_position: int) -> int:
    # Positive means the target would wait longer by accepting the swap.
    return requester_position - target_position


def _validate_swap_window(group: dict, requester: dict, target: dict) -> None:
    if group["status"] not in VALID_GROUP_STATUSES:
        raise ValueError("Position swaps are only available before the group is completed.")

    if requester["status"] != "active" or target["status"] != "active":
        raise ValueError("Both members must be active in the group.")

    if group["status"] == "active":
        current_round = group["current_round"] or 1
        if requester["has_received_payout"] or target["has_received_payout"]:
            raise ValueError("Members who already received payout cannot swap positions.")
        if requester["payout_position"] <= current_round or target["payout_position"] <= current_round:
            raise ValueError("Current or past payout positions cannot be swapped.")


async def request_position_swap(pool: Pool, group_id: str, requester_id: str, target_id: str) -> dict:
    if requester_id == target_id:
        raise ValueError("You cannot request a position swap with yourself.")

    async with pool.acquire() as conn:
        async with conn.transaction():
            group = await conn.fetchrow(
                """
                SELECT id, name, status, current_round
                FROM groups
                WHERE id = $1
                FOR UPDATE
                """,
                group_id,
            )
            if not group:
                raise ValueError("Group not found.")

            requester = await conn.fetchrow(
                """
                SELECT gm.user_id, gm.payout_position, gm.status, gm.has_received_payout, u.full_name
                FROM group_members gm
                JOIN users u ON u.id = gm.user_id
                WHERE gm.group_id = $1 AND gm.user_id = $2
                FOR UPDATE
                """,
                group_id,
                requester_id,
            )
            target = await conn.fetchrow(
                """
                SELECT gm.user_id, gm.payout_position, gm.status, gm.has_received_payout, u.full_name
                FROM group_members gm
                JOIN users u ON u.id = gm.user_id
                WHERE gm.group_id = $1 AND gm.user_id = $2
                FOR UPDATE
                """,
                group_id,
                target_id,
            )
            if not requester:
                raise PermissionError("You must be an active member of this group.")
            if not target:
                raise ValueError("Target member is not in this group.")

            _validate_swap_window(dict(group), dict(requester), dict(target))

            pending_exists = await conn.fetchval(
                """
                SELECT 1
                FROM position_swaps
                WHERE group_id = $1
                  AND status = 'pending'
                  AND (
                    requester_id IN ($2, $3)
                    OR target_id IN ($2, $3)
                  )
                """,
                group_id,
                requester_id,
                target_id,
            )
            if pending_exists:
                raise ValueError("One of these members already has a pending position swap.")

            swap = await conn.fetchrow(
                """
                INSERT INTO position_swaps (
                    group_id, requester_id, target_id,
                    requester_position, target_position, status
                )
                VALUES ($1, $2, $3, $4, $5, 'pending')
                RETURNING *
                """,
                group_id,
                requester_id,
                target_id,
                requester["payout_position"],
                target["payout_position"],
            )

    try:
        await create_notification(
            pool=pool,
            user_id=target_id,
            type="swap_request",
            title="Position swap request",
            message=(
                f"{requester['full_name']} wants to swap payout positions with you in "
                f"{group['name']}. You would move from position {target['payout_position']} "
                f"to position {requester['payout_position']}."
            ),
            metadata={
                "group_id": group_id,
                "swap_id": str(swap["id"]),
                "current_position": target["payout_position"],
                "new_position": requester["payout_position"],
                "wait_delta": _target_wait_delta(requester["payout_position"], target["payout_position"]),
            },
        )
    except Exception as exc:
        logger.warning("[request_position_swap] Swap created but notification failed: %s", exc)

    return await get_position_swap_by_id(pool, str(swap["id"]))


async def list_group_position_swaps(pool: Pool, group_id: str, user_id: str) -> list[dict]:
    async with pool.acquire() as conn:
        await _require_group_member(conn, group_id, user_id)
        rows = await conn.fetch(
            """
            SELECT ps.*,
                   requester.full_name AS requester_name,
                   target.full_name AS target_name
            FROM position_swaps ps
            JOIN users requester ON requester.id = ps.requester_id
            JOIN users target ON target.id = ps.target_id
            WHERE ps.group_id = $1
            ORDER BY ps.requested_at DESC
            """,
            group_id,
        )

    return [_format_swap(row) for row in rows]


async def accept_position_swap(pool: Pool, swap_id: str, user_id: str) -> dict:
    async with pool.acquire() as conn:
        async with conn.transaction():
            swap = await conn.fetchrow(
                """
                SELECT ps.*, g.name AS group_name, g.status AS group_status, g.current_round,
                       g.smart_contract_address
                FROM position_swaps ps
                JOIN groups g ON g.id = ps.group_id
                WHERE ps.id = $1
                FOR UPDATE OF ps
                """,
                swap_id,
            )
            if not swap:
                raise ValueError("Position swap not found.")
            if str(swap["target_id"]) != user_id:
                raise PermissionError("Only the target member can accept this swap.")
            if swap["status"] != "pending":
                raise ValueError("This position swap has already been resolved.")

            members = await conn.fetch(
                """
                SELECT user_id, payout_position, status, has_received_payout
                FROM group_members
                WHERE group_id = $1 AND user_id IN ($2, $3)
                FOR UPDATE
                """,
                swap["group_id"],
                swap["requester_id"],
                swap["target_id"],
            )
            by_user = {str(member["user_id"]): dict(member) for member in members}
            requester = by_user.get(str(swap["requester_id"]))
            target = by_user.get(str(swap["target_id"]))
            if not requester or not target:
                raise ValueError("Both members must still belong to the group.")

            group = {"status": swap["group_status"], "current_round": swap["current_round"]}
            _validate_swap_window(group, requester, target)
            if requester["payout_position"] != swap["requester_position"] or target["payout_position"] != swap["target_position"]:
                raise ValueError("Member payout positions changed after this request was created.")

            requester_wallet = await conn.fetchval(
                "SELECT celo_wallet_address FROM users WHERE id = $1",
                swap["requester_id"],
            )
            target_wallet = await conn.fetchval(
                "SELECT celo_wallet_address FROM users WHERE id = $1",
                swap["target_id"],
            )

            await conn.execute(
                """
                UPDATE group_members
                SET payout_position = CASE
                    WHEN user_id = $2 THEN $5
                    WHEN user_id = $3 THEN $4
                    ELSE payout_position
                END
                WHERE group_id = $1 AND user_id IN ($2, $3)
                """,
                swap["group_id"],
                swap["requester_id"],
                swap["target_id"],
                swap["requester_position"],
                swap["target_position"],
            )

            updated = await conn.fetchrow(
                """
                UPDATE position_swaps
                SET status = 'accepted',
                    resolved_at = NOW()
                WHERE id = $1
                RETURNING *
                """,
                swap_id,
            )

    if _blockchain_enabled():
        if not swap["smart_contract_address"]:
            raise RuntimeError("Cannot execute on-chain swap before the group contract address is stored.")
        if not requester_wallet:
            requester_wallet = (await wallet_service.ensure_user_wallet(pool, str(swap["requester_id"]))).address
        if not target_wallet:
            target_wallet = (await wallet_service.ensure_user_wallet(pool, str(swap["target_id"]))).address
        blockchain_service.BlockchainService(pool=pool).execute_swap(
            swap["smart_contract_address"],
            requester_wallet,
            target_wallet,
        )

    try:
        await create_notification(
            pool=pool,
            user_id=str(swap["requester_id"]),
            type="swap_accepted",
            title="Position swap accepted",
            message=f"Your position swap request in {swap['group_name']} was accepted.",
            metadata={"group_id": str(swap["group_id"]), "swap_id": swap_id},
        )
    except Exception:
        pass

    return await get_position_swap_by_id(pool, str(updated["id"]))


async def decline_position_swap(pool: Pool, swap_id: str, user_id: str) -> dict:
    async with pool.acquire() as conn:
        async with conn.transaction():
            swap = await conn.fetchrow(
                """
                SELECT ps.*, g.name AS group_name
                FROM position_swaps ps
                JOIN groups g ON g.id = ps.group_id
                WHERE ps.id = $1
                FOR UPDATE OF ps
                """,
                swap_id,
            )
            if not swap:
                raise ValueError("Position swap not found.")
            if swap["status"] != "pending":
                raise ValueError("This position swap has already been resolved.")

            if str(swap["target_id"]) == user_id:
                next_status = "declined"
                notify_user_id = str(swap["requester_id"])
                notification_type = "swap_declined"
                notification_message = f"Your position swap request in {swap['group_name']} was declined."
            elif str(swap["requester_id"]) == user_id:
                next_status = "cancelled"
                notify_user_id = str(swap["target_id"])
                notification_type = "swap_cancelled"
                notification_message = f"A position swap request in {swap['group_name']} was cancelled."
            else:
                raise PermissionError("Only the requester or target member can resolve this swap.")

            updated = await conn.fetchrow(
                """
                UPDATE position_swaps
                SET status = $2,
                    resolved_at = NOW()
                WHERE id = $1
                RETURNING *
                """,
                swap_id,
                next_status,
            )

    try:
        await create_notification(
            pool=pool,
            user_id=notify_user_id,
            type=notification_type,
            title="Position swap updated",
            message=notification_message,
            metadata={"group_id": str(swap["group_id"]), "swap_id": swap_id},
        )
    except Exception:
        pass

    return await get_position_swap_by_id(pool, str(updated["id"]))


async def get_position_swap_by_id(pool: Pool, swap_id: str) -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT ps.*,
                   requester.full_name AS requester_name,
                   target.full_name AS target_name
            FROM position_swaps ps
            JOIN users requester ON requester.id = ps.requester_id
            JOIN users target ON target.id = ps.target_id
            WHERE ps.id = $1
            """,
            swap_id,
        )
    if not row:
        raise ValueError("Position swap not found.")
    return _format_swap(row)


def _format_swap(row) -> dict:
    swap = dict(row)
    swap["target_wait_delta"] = _target_wait_delta(swap["requester_position"], swap["target_position"])
    return swap
