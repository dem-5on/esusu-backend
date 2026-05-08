import logging
import secrets
from decimal import Decimal, ROUND_HALF_UP
from asyncpg import Pool
from app.core.config import settings
from app.schemas.group import GroupCreate, GroupUpdate
from app.services import blockchain_service, wallet_service
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

VALID_FREQUENCIES = {"daily", "weekly", "monthly"}
VALID_PAYOUT_ORDERS = {"join_order", "trust_score"}
APPROVED_KYC_STATUSES = {"approved", "verified"}


def _blockchain_enabled() -> bool:
    return bool(settings.ENABLE_BLOCKCHAIN_SYNC)


def _normalize_currency(currency: str | None) -> str:
    return (currency or "GHS").strip().upper()


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _normalize_categories(categories: list[str] | None) -> list[str] | None:
    if not categories:
        return None
    normalized: list[str] = []
    seen: set[str] = set()
    for category in categories:
        cleaned = category.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(cleaned)
    return normalized or None


def _assign_trust_score_positions(members: list[dict], admin_id: str) -> list[tuple[str, int]]:
    non_admin = [member for member in members if str(member["user_id"]) != admin_id]
    admin_member = next((member for member in members if str(member["user_id"]) == admin_id), None)

    non_admin.sort(
        key=lambda member: (
            -(member.get("trust_score") or 0),
            member.get("join_date"),
            str(member["user_id"]),
        )
    )

    ordered: list[tuple[str, int]] = []
    for index, member in enumerate(non_admin, start=1):
        ordered.append((str(member["user_id"]), index))

    if admin_member is not None:
        ordered.append((str(admin_member["user_id"]), len(members)))

    return ordered


async def _sync_created_group_on_chain(pool: Pool, group_row: dict) -> dict:
    if not _blockchain_enabled():
        return group_row

    admin_id = str(group_row["admin_id"])
    admin_wallet = await wallet_service.ensure_user_wallet(pool, admin_id)
    service = blockchain_service.BlockchainService(pool=pool)
    payout_order_type = 1 if group_row["payout_order_type"] == "trust_score" else 0
    threshold_percent = int(Decimal(str(group_row["emergency_approval_threshold"])) * 100)

    tx = service.create_group(
        group_id=str(group_row["id"]),
        admin_address=admin_wallet.address,
        contribution_amount_token_units=service.amount_to_token_units(group_row["contribution_amount"]),
        round_duration_seconds=blockchain_service.round_duration_seconds(group_row["frequency"]),
        max_members=group_row["max_members"],
        emergency_seed_token_units=service.amount_to_token_units(group_row["emergency_fund_seed"]),
        emergency_categories=group_row["emergency_fund_categories"] or [],
        emergency_approval_threshold_percent=threshold_percent,
        payout_order_type=payout_order_type,
    )
    if not tx.contract_address:
        raise RuntimeError("Group contract was created but no contract address was returned.")

    async with pool.acquire() as conn:
        updated = await conn.fetchrow(
            """
            UPDATE groups
            SET smart_contract_address = $2,
                updated_at = NOW()
            WHERE id = $1
            RETURNING *
            """,
            group_row["id"],
            tx.contract_address,
        )
    return dict(updated) if updated else {**group_row, "smart_contract_address": tx.contract_address}


async def _sync_started_cycle_on_chain(pool: Pool, group_id: str) -> None:
    if not _blockchain_enabled():
        return

    async with pool.acquire() as conn:
        group = await conn.fetchrow(
            """
            SELECT id, smart_contract_address, emergency_fund_seed
            FROM groups
            WHERE id = $1
            """,
            group_id,
        )
        members = await conn.fetch(
            """
            SELECT gm.user_id, u.celo_wallet_address
            FROM group_members gm
            JOIN users u ON u.id = gm.user_id
            WHERE gm.group_id = $1 AND gm.status = 'active'
            ORDER BY gm.payout_position ASC
            """,
            group_id,
        )

    if not group or not group["smart_contract_address"]:
        raise RuntimeError("Cannot start on-chain cycle before the group contract address is stored.")

    ordered_addresses: list[str] = []
    for member in members:
        if member["celo_wallet_address"]:
            ordered_addresses.append(member["celo_wallet_address"])
            continue
        wallet = await wallet_service.ensure_user_wallet(pool, str(member["user_id"]))
        ordered_addresses.append(wallet.address)

    service = blockchain_service.BlockchainService(pool=pool)
    contract_address = group["smart_contract_address"]
    emergency_seed = _money(group["emergency_fund_seed"])
    if emergency_seed > 0:
        seed_amount = service.amount_to_token_units(emergency_seed)
        for member in members:
            await service.approve_stable_token(str(member["user_id"]), contract_address, seed_amount)

    service.set_payout_order(contract_address, ordered_addresses)
    service.start_cycle(contract_address)


async def create_group(pool: Pool, admin_id: str, payload: GroupCreate) -> dict:
    """
    Creates a new group and auto-enrolls the admin as the last member in payout order.
    Returns the full group row as a dict.
    """
    if payload.frequency not in VALID_FREQUENCIES:
        raise ValueError(f"Invalid frequency. Must be one of: {', '.join(VALID_FREQUENCIES)}")

    payout_order = payload.payout_order_type or "join_order"
    if payout_order not in VALID_PAYOUT_ORDERS:
        raise ValueError(f"Invalid payout_order_type. Must be one of: {', '.join(VALID_PAYOUT_ORDERS)}")

    currency = _normalize_currency(payload.currency)
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("Currency must be a valid 3-letter ISO code.")

    if payload.max_members < 2 or payload.max_members > 50:
        raise ValueError("max_members must be between 2 and 50.")

    emergency_categories = _normalize_categories(payload.emergency_fund_categories)
    if payload.emergency_fund_seed > 0 and not emergency_categories:
        raise ValueError("At least one emergency fund category is required when emergency_fund_seed is greater than 0.")

    invite_token = secrets.token_urlsafe(48)

    async with pool.acquire() as conn:
        async with conn.transaction():
            admin_row = await conn.fetchrow(
                """
                SELECT id, full_name, kyc_status, is_active
                FROM users
                WHERE id = $1
                """,
                admin_id,
            )
            if not admin_row:
                raise ValueError("Admin user not found.")
            if not admin_row["is_active"]:
                raise ValueError("Inactive users cannot create circles.")
            if (admin_row["kyc_status"] or "").lower() not in APPROVED_KYC_STATUSES:
                raise ValueError("Complete KYC approval before creating a circle.")

            # 1. Insert the group
            group_row = await conn.fetchrow(
                """
                INSERT INTO groups (
                    name, description, admin_id,
                    contribution_amount, frequency, max_members,
                    currency,
                    payout_order_type, emergency_fund_seed, emergency_fund_categories,
                    invite_token, photo_path
                ) VALUES (
                    $1, $2, $3,
                    $4, $5, $6,
                    $7,
                    $8, $9, $10,
                    $11, $12
                ) RETURNING *
                """,
                payload.name,
                payload.description,
                admin_id,
                payload.contribution_amount,
                payload.frequency,
                payload.max_members,
                currency,
                payout_order,
                payload.emergency_fund_seed,
                emergency_categories,
                invite_token,
                payload.photo_path,
            )

            # 2. Enroll admin as last in payout order (admin always goes last)
            await conn.execute(
                """
                INSERT INTO group_members (
                    group_id, user_id, invited_by,
                    invite_level, payout_position
                ) VALUES (
                    $1, $2, NULL,
                    1, $3
                )
                """,
                group_row["id"],
                admin_id,
                payload.max_members,  # admin takes last position
            )

    result = await _sync_created_group_on_chain(pool, dict(group_row))

    try:
        await create_notification(
            pool=pool,
            user_id=admin_id,
            type="group_created",
            title="Circle created",
            message=f"Your circle '{payload.name}' is ready for member invites.",
            metadata={
                "group_id": str(group_row["id"]),
                "group_name": group_row["name"],
                "payout_order_type": payout_order,
                "max_members": payload.max_members,
            },
        )
    except Exception as exc:
        logger.warning("[create_group] Group created but notification failed: %s", exc)

    logger.info("[create_group] Group '%s' created by user %s", payload.name, admin_id)
    return result


async def update_group(pool: Pool, group_id: str, admin_id: str, payload: GroupUpdate) -> dict:
    """
    Updates group settings. Only the admin can do this.
    """
    update_fields = []
    values = []
    
    if payload.name is not None:
        values.append(payload.name)
        update_fields.append(f"name = ${len(values)}")
    if payload.description is not None:
        values.append(payload.description)
        update_fields.append(f"description = ${len(values)}")
    if payload.photo_path is not None:
        values.append(payload.photo_path)
        update_fields.append(f"photo_path = ${len(values)}")
        
    if not update_fields:
        # Fetch and return the current state if nothing to update
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM groups WHERE id = $1", group_id)
        if not row:
            raise ValueError("Group not found.")
        return dict(row)

    values.append(group_id)
    values.append(admin_id)

    query = f"""
        UPDATE groups 
        SET {', '.join(update_fields)}, updated_at = NOW()
        WHERE id = ${len(values)-1} AND admin_id = ${len(values)} AND status = 'forming'
        RETURNING *
    """

    async with pool.acquire() as conn:
        row = await conn.fetchrow(query, *values)
        if not row:
            group_exists = await conn.fetchval("SELECT 1 FROM groups WHERE id = $1", group_id)
            if not group_exists:
                raise ValueError("Group not found.")

            owner_matches = await conn.fetchval(
                "SELECT 1 FROM groups WHERE id = $1 AND admin_id = $2",
                group_id,
                admin_id,
            )
            if not owner_matches:
                raise PermissionError("Only the group admin can update settings.")

            raise PermissionError("Group settings can only be updated before the cycle starts.")

    logger.info("[update_group] Group %s updated by admin %s", group_id, admin_id)
    return dict(row)


async def start_group_cycle(pool: Pool, group_id: str, admin_id: str) -> dict:
    """
    Starts a fully formed group. Only the admin can start the cycle.
    The group must be full, have no pending approvals, and still be in forming status.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            group = await conn.fetchrow(
                """
                SELECT id, name, admin_id, status, max_members, payout_order_type,
                       emergency_fund_seed, emergency_fund_balance
                FROM groups
                WHERE id = $1
                FOR UPDATE
                """,
                group_id,
            )
            if not group:
                raise ValueError("Group not found.")
            if str(group["admin_id"]) != admin_id:
                raise PermissionError("Only the group admin can start the cycle.")
            if group["status"] != "forming":
                raise ValueError("This group has already started or is no longer in forming status.")

            pending_count = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM group_members
                WHERE group_id = $1 AND status = 'pending_approval'
                """,
                group_id,
            )
            if pending_count:
                raise ValueError("All pending member approvals must be resolved before starting the cycle.")

            active_members = await conn.fetch(
                """
                SELECT gm.user_id, gm.join_date, gm.payout_position, u.trust_score
                FROM group_members gm
                JOIN users u ON u.id = gm.user_id
                WHERE gm.group_id = $1 AND gm.status = 'active'
                ORDER BY gm.join_date ASC, gm.created_at ASC
                """,
                group_id,
            )
            if len(active_members) != group["max_members"]:
                raise ValueError("All member slots must be filled before the cycle can start.")

            if group["payout_order_type"] == "trust_score":
                for user_id, position in _assign_trust_score_positions(active_members, admin_id):
                    await conn.execute(
                        """
                        UPDATE group_members
                        SET payout_position = $1
                        WHERE group_id = $2 AND user_id = $3
                        """,
                        position,
                        group_id,
                        user_id,
                    )

            group_row = await conn.fetchrow(
                """
                UPDATE groups
                SET status = 'active',
                    current_round = 1,
                    emergency_fund_balance = CASE
                        WHEN emergency_fund_balance = 0 THEN $2
                        ELSE emergency_fund_balance
                    END,
                    cycle_start_date = COALESCE(cycle_start_date, NOW()),
                    updated_at = NOW()
                WHERE id = $1
                RETURNING *
                """,
                group_id,
                _money(group["emergency_fund_seed"]) * len(active_members),
            )

    await _sync_started_cycle_on_chain(pool, group_id)

    try:
        await create_notification(
            pool=pool,
            user_id=admin_id,
            type="cycle_started",
            title="Cycle started",
            message=f"Your circle '{group_row['name']}' is now active.",
            metadata={"group_id": str(group_row["id"]), "group_name": group_row["name"], "round": 1},
        )
    except Exception as exc:
        logger.warning("[start_group_cycle] Group started but notification failed: %s", exc)

    logger.info("[start_group_cycle] Group %s started by admin %s", group_id, admin_id)
    return dict(group_row)


async def request_group_close(pool: Pool, group_id: str, admin_id: str) -> dict:
    async with pool.acquire() as conn:
        group = await conn.fetchrow(
            """
            SELECT id, name, admin_id, status, smart_contract_address
            FROM groups
            WHERE id = $1
            """,
            group_id,
        )
        if not group:
            raise ValueError("Group not found.")
        if str(group["admin_id"]) != admin_id:
            raise PermissionError("Only the group admin can request group closure.")
        if group["status"] != "active":
            raise ValueError("Only active groups can request member-approved closure.")

        eligible_count = await conn.fetchval(
            """
            SELECT COUNT(*)
            FROM group_members
            WHERE group_id = $1
              AND user_id <> $2
              AND status = 'active'
            """,
            group_id,
            admin_id,
        )

    tx_hash = None
    if _blockchain_enabled():
        if not group["smart_contract_address"]:
            raise RuntimeError("Cannot request on-chain group closure before the contract address is stored.")
        tx = await blockchain_service.BlockchainService(pool=pool).request_close_group(
            group["smart_contract_address"],
            admin_id,
        )
        tx_hash = tx.tx_hash

    return {
        "group_id": group["id"],
        "status": "close_requested",
        "required_approvals": (eligible_count // 2) + 1 if eligible_count else 0,
        "tx_hash": tx_hash,
    }


async def approve_group_close(pool: Pool, group_id: str, member_id: str) -> dict:
    async with pool.acquire() as conn:
        group = await conn.fetchrow(
            """
            SELECT id, name, admin_id, status, smart_contract_address
            FROM groups
            WHERE id = $1
            """,
            group_id,
        )
        if not group:
            raise ValueError("Group not found.")
        if group["status"] != "active":
            raise ValueError("Only active groups can be closed through member approval.")
        if str(group["admin_id"]) == member_id:
            raise PermissionError("The group admin cannot approve their own close request.")

        is_member = await conn.fetchval(
            """
            SELECT 1
            FROM group_members
            WHERE group_id = $1 AND user_id = $2 AND status = 'active'
            """,
            group_id,
            member_id,
        )
        if not is_member:
            raise PermissionError("Only active group members can approve closure.")

    tx_hash = None
    if _blockchain_enabled():
        if not group["smart_contract_address"]:
            raise RuntimeError("Cannot approve on-chain group closure before the contract address is stored.")
        tx = await blockchain_service.BlockchainService(pool=pool).approve_close_group(
            group["smart_contract_address"],
            member_id,
        )
        tx_hash = tx.tx_hash

    return {"group_id": group["id"], "status": "close_approval_recorded", "tx_hash": tx_hash}


async def finalize_group_close(pool: Pool, group_id: str, admin_id: str) -> dict:
    async with pool.acquire() as conn:
        group = await conn.fetchrow(
            """
            SELECT id, admin_id, status, smart_contract_address
            FROM groups
            WHERE id = $1
            """,
            group_id,
        )
        if not group:
            raise ValueError("Group not found.")
        if str(group["admin_id"]) != admin_id:
            raise PermissionError("Only the group admin can finalize group closure.")
        if group["status"] not in {"active", "completed"}:
            raise ValueError("Only active or completed groups can be closed.")

    tx_hash = None
    if _blockchain_enabled():
        if not group["smart_contract_address"]:
            raise RuntimeError("Cannot close group on-chain before the contract address is stored.")
        tx = blockchain_service.BlockchainService(pool=pool).close_group(group["smart_contract_address"])
        tx_hash = tx.tx_hash
    else:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE groups
                SET status = 'closed',
                    cycle_end_date = COALESCE(cycle_end_date, NOW()),
                    updated_at = NOW()
                WHERE id = $1
                """,
                group_id,
            )

    return {"group_id": group["id"], "status": "close_submitted", "tx_hash": tx_hash}


async def get_user_groups(pool: Pool, user_id: str) -> list[dict]:
    """
    Returns all groups where the user is a member.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT g.*
            FROM groups g
            JOIN group_members gm ON gm.group_id = g.id
            WHERE gm.user_id = $1
            ORDER BY g.created_at DESC
            """,
            user_id,
        )
    return [dict(r) for r in rows]


async def get_group_by_id(pool: Pool, group_id: str, user_id: str) -> dict | None:
    """
    Returns a single group if the requesting user is a member of it.
    """
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT g.*
            FROM groups g
            JOIN group_members gm ON gm.group_id = g.id
            WHERE g.id = $1 AND gm.user_id = $2
            """,
            group_id,
            user_id,
        )
    return dict(row) if row else None


async def get_group_members(pool: Pool, group_id: str) -> list[dict]:
    """
    Returns a list of members for the group.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT gm.user_id, gm.invite_level, gm.payout_position, gm.status,
                   u.full_name, u.trust_score, u.kyc_status,
                   inv.full_name AS invited_by_name
            FROM group_members gm
            JOIN users u ON u.id = gm.user_id
            LEFT JOIN users inv ON inv.id = gm.invited_by
            WHERE gm.group_id = $1 AND gm.status IN ('active', 'completed', 'defaulted')
            ORDER BY gm.payout_position ASC NULLS LAST
            """,
            group_id,
        )
    return [dict(r) for r in rows]
