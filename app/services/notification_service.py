import logging
from asyncpg import Pool
import json

logger = logging.getLogger(__name__)

async def create_notification(
    pool: Pool,
    user_id: str,
    type: str,
    title: str,
    message: str,
    channel: str = "in_app",
    metadata: dict | None = None
) -> dict:
    """Creates a new notification for a user."""
    async with pool.acquire() as conn:
        meta_json = json.dumps(metadata) if metadata else None
        
        row = await conn.fetchrow(
            """
            INSERT INTO notifications (user_id, type, title, message, channel, metadata)
            VALUES ($1, $2, $3, $4, $5, $6::jsonb)
            RETURNING *
            """,
            user_id, type, title, message, channel, meta_json
        )
        
        # In a real system, if channel == 'whatsapp', we would trigger the SMS/WhatsApp service here
        logger.info("[create_notification] Sent %s notification to user %s", type, user_id)
        
        # Parse metadata back to dict for the response if it exists
        res = dict(row)
        if res.get("metadata") and isinstance(res["metadata"], str):
            res["metadata"] = json.loads(res["metadata"])
            
        return res

async def get_user_notifications(pool: Pool, user_id: str) -> list[dict]:
    """Fetches all notifications for a user, ordered by sent_at descending."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT * FROM notifications
            WHERE user_id = $1
            ORDER BY sent_at DESC
            LIMIT 100
            """,
            user_id
        )
        
        results = []
        for row in rows:
            res = dict(row)
            if res.get("metadata") and isinstance(res["metadata"], str):
                res["metadata"] = json.loads(res["metadata"])
            results.append(res)
            
        return results

async def mark_as_read(pool: Pool, notification_id: str, user_id: str) -> bool:
    """Marks a specific notification as read."""
    async with pool.acquire() as conn:
        res = await conn.execute(
            """
            UPDATE notifications
            SET is_read = true
            WHERE id = $1 AND user_id = $2
            """,
            notification_id, user_id
        )
        return res == "UPDATE 1"

async def get_unread_count(pool: Pool, user_id: str) -> int:
    """Returns the total number of unread notifications for a user."""
    async with pool.acquire() as conn:
        count = await conn.fetchval(
            """
            SELECT COUNT(*) FROM notifications
            WHERE user_id = $1 AND is_read = false
            """,
            user_id
        )
        return count or 0
