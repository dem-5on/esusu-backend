import logging
import secrets
from asyncpg import Pool
from app.schemas.group import GroupCreate, GroupUpdate

logger = logging.getLogger(__name__)

VALID_FREQUENCIES = {"daily", "weekly", "monthly"}
VALID_PAYOUT_ORDERS = {"join_order", "trust_score"}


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

    invite_token = secrets.token_urlsafe(48)

    async with pool.acquire() as conn:
        async with conn.transaction():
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
                (payload.currency or "GHS").upper(),
                payout_order,
                payload.emergency_fund_seed,
                payload.emergency_fund_categories,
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

    logger.info("[create_group] Group '%s' created by user %s", payload.name, admin_id)
    return dict(group_row)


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
        WHERE id = ${len(values)-1} AND admin_id = ${len(values)}
        RETURNING *
    """
    
    async with pool.acquire() as conn:
        row = await conn.fetchrow(query, *values)
        if not row:
            raise PermissionError("Only the group admin can update settings or group not found.")
            
    logger.info("[update_group] Group %s updated by admin %s", group_id, admin_id)
    return dict(row)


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
