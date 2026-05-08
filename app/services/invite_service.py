import logging
import secrets
from asyncpg import Pool
from datetime import datetime, timedelta, timezone
from app.core.config import settings
from app.services import blockchain_service, wallet_service
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)

MAX_INVITE_DEPTH = 3
INVITE_EXPIRY_DAYS = 7


def _blockchain_enabled() -> bool:
    return bool(settings.ENABLE_BLOCKCHAIN_SYNC)


async def _sync_member_added_on_chain(
    pool: Pool,
    group_id: str,
    member_user_id: str,
    guarantor_user_id: str,
    invite_level: int,
) -> None:
    if not _blockchain_enabled():
        return

    async with pool.acquire() as conn:
        group = await conn.fetchrow(
            "SELECT smart_contract_address FROM groups WHERE id = $1",
            group_id,
        )
    if not group or not group["smart_contract_address"]:
        raise RuntimeError("Cannot add member on-chain before the group contract address is stored.")

    member_wallet = await wallet_service.ensure_user_wallet(pool, member_user_id)
    guarantor_wallet = await wallet_service.ensure_user_wallet(pool, guarantor_user_id)
    service = blockchain_service.BlockchainService(pool=pool)
    service.add_member(
        group["smart_contract_address"],
        member_wallet.address,
        guarantor_wallet.address,
        invite_level,
    )


# ---------------------------------------------------------------------------
# Helper: fetch a member's invite_level in a group (None if not a member)
# ---------------------------------------------------------------------------
async def _get_member_invite_level(conn, group_id: str, user_id: str) -> int | None:
    row = await conn.fetchrow(
        "SELECT invite_level FROM group_members WHERE group_id = $1 AND user_id = $2",
        group_id,
        user_id,
    )
    return row["invite_level"] if row else None


# ---------------------------------------------------------------------------
# Generate an invite link for a group member
# ---------------------------------------------------------------------------
async def generate_invite(pool: Pool, group_id: str, inviter_id: str) -> dict:
    """
    Creates a new invite token for the given member.
    - Admin (invite_level = None — they are level 0, their invites produce level 1).
    - Level 1 member produces level 2 invites (requires admin approval).
    - Level 2 member produces level 3 invites (requires admin approval).
    - Level 3 member CANNOT invite.
    """
    async with pool.acquire() as conn:
        # Is this person the group admin?
        group_row = await conn.fetchrow(
            "SELECT admin_id, status, max_members FROM groups WHERE id = $1",
            group_id,
        )
        if not group_row:
            raise ValueError("Group not found.")
        if group_row["status"] != "forming":
            raise ValueError("Invites can only be sent while the group is forming.")

        # Count current active+pending members
        member_count = await conn.fetchval(
            """
            SELECT COUNT(*) FROM group_members
            WHERE group_id = $1 AND status IN ('active', 'pending_approval')
            """,
            group_id,
        )
        if member_count >= group_row["max_members"]:
            raise ValueError("Group is already full.")

        is_admin = str(group_row["admin_id"]) == inviter_id

        if is_admin:
            new_invite_level = 1
            requires_approval = False
        else:
            inviter_level = await _get_member_invite_level(conn, group_id, inviter_id)
            if inviter_level is None:
                raise ValueError("You are not a member of this group.")
            if inviter_level >= MAX_INVITE_DEPTH:
                raise ValueError(
                    f"You have reached the maximum invite depth ({MAX_INVITE_DEPTH}). "
                    "You cannot invite anyone further."
                )
            new_invite_level = inviter_level + 1
            requires_approval = True

        token = secrets.token_urlsafe(56)
        expires_at = datetime.now(timezone.utc) + timedelta(days=INVITE_EXPIRY_DAYS)

        invite_row = await conn.fetchrow(
            """
            INSERT INTO group_invites (
                group_id, inviter_id, invite_level, token,
                requires_admin_approval, expires_at
            ) VALUES ($1, $2, $3, $4, $5, $6)
            RETURNING *
            """,
            group_id,
            inviter_id,
            new_invite_level,
            token,
            requires_approval,
            expires_at,
        )

    logger.info(
        "[generate_invite] User %s created level-%s invite for group %s",
        inviter_id,
        new_invite_level,
        group_id,
    )
    return dict(invite_row)


# ---------------------------------------------------------------------------
# Get invite details from token (public — no auth required)
# ---------------------------------------------------------------------------
async def get_invite_details(pool: Pool, token: str) -> dict:
    async with pool.acquire() as conn:
        invite = await conn.fetchrow(
            """
            SELECT gi.*, g.name AS group_name, g.description AS group_description,
                   g.contribution_amount, g.frequency, g.max_members, g.status AS group_status,
                   g.payout_order_type, g.emergency_fund_seed,
                   u.full_name AS inviter_name, u.trust_score AS inviter_trust_score,
                   (SELECT COUNT(*) FROM group_members
                    WHERE group_id = g.id AND status IN ('active','pending_approval')) AS current_members
            FROM group_invites gi
            JOIN groups g ON g.id = gi.group_id
            JOIN users u ON u.id = gi.inviter_id
            WHERE gi.token = $1
            """,
            token,
        )

    if not invite:
        raise ValueError("Invite not found.")

    now = datetime.now(timezone.utc)

    if invite["status"] != "pending":
        raise ValueError(f"This invite has already been {invite['status']}.")

    if invite["expires_at"] and invite["expires_at"] < now:
        raise ValueError("This invite link has expired.")

    if invite["group_status"] != "forming":
        raise ValueError("This group is no longer accepting new members.")

    return dict(invite)


# ---------------------------------------------------------------------------
# Accept an invite
# ---------------------------------------------------------------------------
async def accept_invite(pool: Pool, token: str, user_id: str) -> dict:
    """
    Adds the user to the group.
    - Level 1: joins immediately as 'active'
    - Level 2 / 3: joins as 'pending_approval' — admin must approve
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            invite = await conn.fetchrow(
                "SELECT * FROM group_invites WHERE token = $1 FOR UPDATE",
                token,
            )
            if not invite:
                raise ValueError("Invite not found.")
            if invite["status"] != "pending":
                raise ValueError(f"This invite has already been {invite['status']}.")

            now = datetime.now(timezone.utc)
            if invite["expires_at"] and invite["expires_at"] < now:
                raise ValueError("This invite link has expired.")

            # Check the group is still forming and not full
            group = await conn.fetchrow(
                """
                SELECT admin_id, name, status, max_members, smart_contract_address
                FROM groups
                WHERE id = $1
                """,
                invite["group_id"],
            )
            if group["status"] != "forming":
                raise ValueError("This group is no longer accepting new members.")

            member_count = await conn.fetchval(
                """
                SELECT COUNT(*) FROM group_members
                WHERE group_id = $1 AND status IN ('active', 'pending_approval')
                """,
                invite["group_id"],
            )
            if member_count >= group["max_members"]:
                raise ValueError("The group is already full.")

            # Check user isn't already in this group
            existing = await conn.fetchval(
                "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2",
                invite["group_id"],
                user_id,
            )
            if existing:
                raise ValueError("You are already a member of this group.")

            # Determine join status
            member_status = (
                "active"
                if invite["invite_level"] == 1
                else "pending_approval"
            )

            # Assign next available payout position
            # Positions 1..max_members. Admin holds the last slot.
            # New members get the next lowest unfilled position (leaving last for admin).
            taken_positions = await conn.fetch(
                "SELECT payout_position FROM group_members WHERE group_id = $1",
                invite["group_id"],
            )
            taken = {r["payout_position"] for r in taken_positions}
            max_pos = group["max_members"]
            # Fill from position 1 upward, leave the last position for the admin
            position = next(
                p for p in range(1, max_pos) if p not in taken
            )

            await conn.execute(
                """
                INSERT INTO group_members (
                    group_id, user_id, invited_by, invite_level,
                    payout_position, status
                ) VALUES ($1, $2, $3, $4, $5, $6)
                """,
                invite["group_id"],
                user_id,
                invite["inviter_id"],
                invite["invite_level"],
                position,
                member_status,
            )

            # Mark invite as accepted
            await conn.execute(
                """
                UPDATE group_invites
                SET status = 'accepted', accepted_by = $1, updated_at = NOW()
                WHERE token = $2
                """,
                user_id,
                token,
            )

            # Send notification if approval is required
            if member_status == "pending_approval":
                user_row = await conn.fetchrow("SELECT full_name FROM users WHERE id = $1", user_id)
                user_name = user_row["full_name"] if user_row else "A user"
                
                await create_notification(
                    pool=pool,
                    user_id=str(group["admin_id"]),
                    type="group_invite",
                    title="Member Approval Required",
                    message=f"{user_name} has requested to join '{group['name']}'.",
                    metadata={
                        "user_id": user_id,
                        "group_id": str(invite["group_id"]),
                        "group_name": group["name"],
                        "user_name": user_name
                    }
                )

    if member_status == "active":
        await _sync_member_added_on_chain(
            pool,
            str(invite["group_id"]),
            user_id,
            str(invite["inviter_id"]),
            invite["invite_level"],
        )

    result = {
        "group_id": str(invite["group_id"]),
        "invite_level": invite["invite_level"],
        "payout_position": position,
        "status": member_status,
        "requires_approval": member_status == "pending_approval",
        "message": (
            "You have joined the group successfully!"
            if member_status == "active"
            else "Your request to join has been sent to the group admin for approval."
        ),
    }

    logger.info(
        "[accept_invite] User %s accepted invite to group %s as level %s (%s)",
        user_id,
        invite["group_id"],
        invite["invite_level"],
        member_status,
    )
    return result


# ---------------------------------------------------------------------------
# Decline an invite
# ---------------------------------------------------------------------------
async def decline_invite(pool: Pool, token: str, user_id: str) -> dict:
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE group_invites
            SET status = 'declined', updated_at = NOW()
            WHERE token = $1 AND status = 'pending'
            """,
            token,
        )
    if result == "UPDATE 0":
        raise ValueError("Invite not found or already actioned.")
    logger.info("[decline_invite] User %s declined invite token %s", user_id, token)
    return {"message": "Invitation declined."}


# ---------------------------------------------------------------------------
# Admin: approve or reject a pending member
# ---------------------------------------------------------------------------
async def admin_review_member(
    pool: Pool, group_id: str, admin_id: str, member_user_id: str, approve: bool
) -> dict:
    async with pool.acquire() as conn:
        # Verify requester is the admin
        group = await conn.fetchrow(
            "SELECT admin_id, smart_contract_address FROM groups WHERE id = $1", group_id
        )
        if not group:
            raise ValueError("Group not found.")
        if str(group["admin_id"]) != admin_id:
            raise PermissionError("Only the group admin can approve members.")

        member = await conn.fetchrow(
            """
            SELECT invited_by, invite_level
            FROM group_members
            WHERE group_id = $1 AND user_id = $2 AND status = 'pending_approval'
            """,
            group_id,
            member_user_id,
        )
        if not member:
            raise ValueError("No pending member found with that ID.")

        new_status = "active" if approve else "removed"
        result = await conn.execute(
            """
            UPDATE group_members
            SET status = $1
            WHERE group_id = $2 AND user_id = $3 AND status = 'pending_approval'
            """,
            new_status,
            group_id,
            member_user_id,
        )

    if result == "UPDATE 0":
        raise ValueError("No pending member found with that ID.")

    if approve:
        await _sync_member_added_on_chain(
            pool,
            group_id,
            member_user_id,
            str(member["invited_by"]),
            member["invite_level"],
        )

    action = "approved" if approve else "rejected"
    logger.info(
        "[admin_review_member] Admin %s %s user %s in group %s",
        admin_id,
        action,
        member_user_id,
        group_id,
    )
    return {"message": f"Member {action} successfully."}


# ---------------------------------------------------------------------------
# List pending members awaiting admin approval
# ---------------------------------------------------------------------------
async def get_pending_members(pool: Pool, group_id: str, admin_id: str) -> list[dict]:
    async with pool.acquire() as conn:
        group = await conn.fetchrow(
            "SELECT admin_id FROM groups WHERE id = $1", group_id
        )
        if not group:
            raise ValueError("Group not found.")
        if str(group["admin_id"]) != admin_id:
            raise PermissionError("Only the group admin can view pending members.")

        rows = await conn.fetch(
            """
            SELECT gm.user_id, gm.invite_level, gm.invited_by, gm.payout_position,
                   gm.created_at, u.full_name, u.trust_score,
                   inv.full_name AS inviter_name
            FROM group_members gm
            JOIN users u ON u.id = gm.user_id
            LEFT JOIN users inv ON inv.id = gm.invited_by
            WHERE gm.group_id = $1 AND gm.status = 'pending_approval'
            ORDER BY gm.created_at ASC
            """,
            group_id,
        )
    return [dict(r) for r in rows]
