import logging
from asyncpg import Pool
from uuid import UUID

logger = logging.getLogger(__name__)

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
        # Check if raiser is in group
        raiser_member = await conn.fetchval(
            "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2",
            group_id, raised_by
        )
        if not raiser_member:
            raise ValueError("You must be a member of this group to raise a dispute.")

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
        
        # Fetch the names to match the expected response
        full_row = await conn.fetchrow(
            """
            SELECT d.*, 
                   u1.full_name AS raised_by_name, 
                   u2.full_name AS against_user_name
            FROM disputes d
            JOIN users u1 ON u1.id = d.raised_by
            JOIN users u2 ON u2.id = d.against_user
            WHERE d.id = $1
            """,
            row["id"]
        )
        
        logger.info("[create_dispute] User %s raised dispute against %s in group %s", raised_by, against_user_id, group_id)
        return dict(full_row)


async def get_group_disputes(pool: Pool, group_id: str, user_id: str) -> list[dict]:
    """
    Returns all disputes for a group. 
    Requires the requesting user to be a member of the group.
    """
    async with pool.acquire() as conn:
        # Check if user is in group
        is_member = await conn.fetchval(
            "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2",
            group_id, user_id
        )
        if not is_member:
            raise ValueError("You must be a member of this group to view disputes.")

        rows = await conn.fetch(
            """
            SELECT d.*, 
                   u1.full_name AS raised_by_name, 
                   u2.full_name AS against_user_name
            FROM disputes d
            JOIN users u1 ON u1.id = d.raised_by
            JOIN users u2 ON u2.id = d.against_user
            WHERE d.group_id = $1
            ORDER BY d.created_at DESC
            """,
            group_id
        )
        
        return [dict(r) for r in rows]
