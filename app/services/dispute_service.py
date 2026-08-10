import logging
from asyncpg import Pool

from app.services.notification_service import create_notification
from app.services import reputation_service

logger = logging.getLogger(__name__)

OPEN_STATUSES = {"open", "under_review", "escalated"}
FINAL_STATUSES = {"resolved", "dismissed"}
VALID_RESOLUTION_OUTCOMES = FINAL_STATUSES | {"escalated"}


async def _require_group_member(conn, group_id: str, user_id: str) -> None:
    is_member = await conn.fetchval(
        "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2",
        group_id,
        user_id,
    )
    if not is_member:
        raise ValueError("You must be a member of this group.")


async def _require_group_admin(conn, group_id: str, user_id: str) -> None:
    is_admin = await conn.fetchval(
        "SELECT 1 FROM groups WHERE id = $1 AND admin_id = $2",
        group_id,
        user_id,
    )
    if not is_admin:
        raise PermissionError("Only the group admin can review disputes.")


async def _fetch_dispute_with_names(conn, dispute_id: str) -> dict:
    row = await conn.fetchrow(
        """
        SELECT d.*,
               u1.full_name AS raised_by_name,
               u2.full_name AS against_user_name,
               reviewer.full_name AS reviewed_by_name
        FROM disputes d
        JOIN users u1 ON u1.id = d.raised_by
        JOIN users u2 ON u2.id = d.against_user
        LEFT JOIN users reviewer ON reviewer.id = d.reviewed_by
        WHERE d.id = $1
        """,
        dispute_id,
    )
    if not row:
        raise ValueError("Dispute not found.")
    return dict(row)


async def _notify_dispute_parties(pool: Pool, dispute: dict, *, title: str, message: str) -> None:
    metadata = {
        "group_id": str(dispute["group_id"]),
        "dispute_id": str(dispute["id"]),
        "status": dispute["status"],
    }
    recipients = {str(dispute["raised_by"]), str(dispute["against_user"])}
    for user_id in recipients:
        await create_notification(
            pool,
            user_id=user_id,
            type="dispute",
            title=title,
            message=message,
            metadata=metadata,
        )

async def create_dispute(
    pool: Pool, 
    group_id: str, 
    raised_by: str, 
    against_user_id: str, 
    dispute_type: str, 
    description: str,
    evidence_path: str | None = None
) -> dict:
    """
    Creates a new dispute in the group.
    Validates that both the raiser and target are members of the group.
    """
    async with pool.acquire() as conn:
        await _require_group_member(conn, group_id, raised_by)
        if raised_by == against_user_id:
            raise ValueError("You cannot raise a dispute against yourself.")

        # Check if target is in group
        target_member = await conn.fetchval(
            "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2",
            group_id, against_user_id
        )
        if not target_member:
            raise ValueError("The user you are disputing is not a member of this group.")

        row = await conn.fetchrow(
            """
            INSERT INTO disputes (
                group_id, raised_by, against_user, dispute_type, description, evidence_path, status
            ) VALUES (
                $1, $2, $3, $4, $5, $6, 'open'
            ) RETURNING *
            """,
            group_id, raised_by, against_user_id, dispute_type, description, evidence_path
        )
        
        full_row = await _fetch_dispute_with_names(conn, row["id"])
        
        logger.info("[create_dispute] User %s raised dispute against %s in group %s", raised_by, against_user_id, group_id)
        return full_row


async def get_group_disputes(pool: Pool, group_id: str, user_id: str) -> list[dict]:
    """
    Returns all disputes for a group. 
    Requires the requesting user to be a member of the group.
    """
    async with pool.acquire() as conn:
        await _require_group_member(conn, group_id, user_id)

        rows = await conn.fetch(
            """
            SELECT d.*, 
                   u1.full_name AS raised_by_name, 
                   u2.full_name AS against_user_name,
                   reviewer.full_name AS reviewed_by_name
            FROM disputes d
            JOIN users u1 ON u1.id = d.raised_by
            JOIN users u2 ON u2.id = d.against_user
            LEFT JOIN users reviewer ON reviewer.id = d.reviewed_by
            WHERE d.group_id = $1
            ORDER BY d.created_at DESC
            """,
            group_id
        )
        
        return [dict(r) for r in rows]


async def mark_dispute_under_review(pool: Pool, group_id: str, dispute_id: str, admin_id: str, note: str | None = None) -> dict:
    async with pool.acquire() as conn:
        await _require_group_admin(conn, group_id, admin_id)

        row = await conn.fetchrow(
            """
            UPDATE disputes
            SET status = 'under_review',
                reviewed_by = $3,
                resolution = COALESCE($4, resolution),
                updated_at = NOW()
            WHERE id = $1
              AND group_id = $2
              AND status = 'open'
            RETURNING id
            """,
            dispute_id,
            group_id,
            admin_id,
            note,
        )
        if not row:
            existing = await conn.fetchrow("SELECT status FROM disputes WHERE id = $1 AND group_id = $2", dispute_id, group_id)
            if not existing:
                raise ValueError("Dispute not found.")
            if existing["status"] in FINAL_STATUSES:
                raise ValueError("Finalized disputes cannot be reopened.")
            raise ValueError("Only open disputes can be moved under review.")

        dispute = await _fetch_dispute_with_names(conn, dispute_id)

    await _notify_dispute_parties(
        pool,
        dispute,
        title="Dispute under review",
        message="Your group admin has started reviewing a dispute.",
    )
    return dispute


async def resolve_dispute(
    pool: Pool,
    group_id: str,
    dispute_id: str,
    admin_id: str,
    *,
    outcome: str,
    resolution: str,
) -> dict:
    normalized_outcome = outcome.strip().lower()
    if normalized_outcome not in VALID_RESOLUTION_OUTCOMES:
        raise ValueError("Outcome must be resolved, dismissed, or escalated.")

    async with pool.acquire() as conn:
        async with conn.transaction():
            await _require_group_admin(conn, group_id, admin_id)
            existing = await conn.fetchrow(
                """
                SELECT *
                FROM disputes
                WHERE id = $1 AND group_id = $2
                FOR UPDATE
                """,
                dispute_id,
                group_id,
            )
            if not existing:
                raise ValueError("Dispute not found.")
            if existing["status"] in FINAL_STATUSES:
                raise ValueError("Dispute is already finalized.")

            row = await conn.fetchrow(
                """
                UPDATE disputes
                SET status = $4,
                    reviewed_by = $3,
                    resolution = $5,
                    escalated_at = CASE WHEN $4 = 'escalated' THEN NOW() ELSE escalated_at END,
                    resolved_at = CASE WHEN $4 IN ('resolved', 'dismissed') THEN NOW() ELSE resolved_at END,
                    updated_at = NOW()
                WHERE id = $1 AND group_id = $2
                RETURNING id
                """,
                dispute_id,
                group_id,
                admin_id,
                normalized_outcome,
                resolution,
            )

            if normalized_outcome == "resolved":
                event_type = "fraud_flag" if existing["dispute_type"] == "fraud" else "confirmed_dispute"
                await reputation_service.record_reputation_event(
                    conn,
                    user_id=str(existing["against_user"]),
                    group_id=group_id,
                    event_type=event_type,
                    description=f"Dispute confirmed by group admin: {existing['dispute_type']}.",
                )

            dispute = await _fetch_dispute_with_names(conn, row["id"])

    title_by_status = {
        "resolved": "Dispute resolved",
        "dismissed": "Dispute dismissed",
        "escalated": "Dispute escalated",
    }
    await _notify_dispute_parties(
        pool,
        dispute,
        title=title_by_status[normalized_outcome],
        message=resolution[:200],
    )
    return dispute
