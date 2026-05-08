import logging
from asyncpg import Pool
import json

logger = logging.getLogger(__name__)
WHATSAPP_NOTIFICATIONS_AVAILABLE = False


def _preferences_response(row: dict) -> dict:
    return {
        "whatsapp_enabled": bool(row.get("whatsapp_enabled", False)),
        "sms_enabled": bool(row.get("sms_enabled", True)),
        "in_app_enabled": bool(row.get("in_app_enabled", True)),
        "whatsapp_available": WHATSAPP_NOTIFICATIONS_AVAILABLE,
        "updated_at": row.get("updated_at"),
    }


async def get_notification_preferences(pool: Pool, user_id: str) -> dict:
    """Fetches or creates the user's notification preferences."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO notification_preferences (user_id)
            VALUES ($1)
            ON CONFLICT (user_id) DO UPDATE SET user_id = EXCLUDED.user_id
            RETURNING whatsapp_enabled, sms_enabled, in_app_enabled, updated_at
            """,
            user_id,
        )
    return _preferences_response(dict(row))


async def update_notification_preferences(
    pool: Pool,
    user_id: str,
    *,
    whatsapp_enabled: bool | None = None,
    sms_enabled: bool | None = None,
    in_app_enabled: bool | None = None,
) -> dict:
    """Updates any provided notification preference fields."""
    if whatsapp_enabled is not None and not WHATSAPP_NOTIFICATIONS_AVAILABLE:
        raise ValueError("WhatsApp notifications are not available yet.")

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO notification_preferences (
                user_id, whatsapp_enabled, sms_enabled, in_app_enabled
            )
            VALUES (
                $1,
                COALESCE($2, false),
                COALESCE($3, true),
                COALESCE($4, true)
            )
            ON CONFLICT (user_id) DO UPDATE
            SET whatsapp_enabled = COALESCE($2, notification_preferences.whatsapp_enabled),
                sms_enabled = COALESCE($3, notification_preferences.sms_enabled),
                in_app_enabled = COALESCE($4, notification_preferences.in_app_enabled),
                updated_at = NOW()
            RETURNING whatsapp_enabled, sms_enabled, in_app_enabled, updated_at
            """,
            user_id,
            whatsapp_enabled,
            sms_enabled,
            in_app_enabled,
        )

    return _preferences_response(dict(row))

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
