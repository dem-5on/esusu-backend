from asyncpg import Pool


SCORE_EVENTS = {
    "on_time_payment": 2,
    "late_payment": 0,
    "missed_payment": -5,
    "cycle_completed": 10,
    "successful_invite": 5,
    "default": -15,
    "invitee_defaulted": -5,
    "confirmed_dispute": -8,
    "fraud_flag": -50,
}


def get_trust_badge(score: int) -> str:
    if score >= 85:
        return "gold"
    if score >= 70:
        return "silver"
    if score >= 55:
        return "bronze"
    return "building"


async def record_reputation_event(
    conn,
    *,
    user_id: str,
    event_type: str,
    description: str,
    group_id: str | None = None,
    score_change: int | None = None,
) -> dict:
    if score_change is None:
        if event_type not in SCORE_EVENTS:
            raise ValueError("Unknown reputation event type.")
        score_change = SCORE_EVENTS[event_type]

    event = await conn.fetchrow(
        """
        INSERT INTO reputation_events (
            user_id, group_id, event_type, score_change, description
        )
        VALUES ($1, $2, $3, $4, $5)
        RETURNING *
        """,
        user_id,
        group_id,
        event_type,
        score_change,
        description[:200],
    )

    if score_change:
        await conn.execute(
            """
            UPDATE users
            SET trust_score = LEAST(100, GREATEST(0, trust_score + $2)),
                updated_at = NOW()
            WHERE id = $1
            """,
            user_id,
            score_change,
        )

    return dict(event)


async def get_user_trust_score(pool: Pool, user_id: str) -> dict:
    async with pool.acquire() as conn:
        user = await conn.fetchrow(
            """
            SELECT id, trust_score
            FROM users
            WHERE id = $1
            """,
            user_id,
        )
        if not user:
            raise ValueError("User not found.")

        history = await conn.fetch(
            """
            SELECT *
            FROM reputation_events
            WHERE user_id = $1
            ORDER BY created_at DESC
            LIMIT 50
            """,
            user_id,
        )

    score = user["trust_score"]
    return {
        "user_id": user["id"],
        "trust_score": score,
        "badge": get_trust_badge(score),
        "history": [dict(row) for row in history],
    }


async def apply_contribution_reputation(conn, contribution: dict) -> dict | None:
    if contribution["status"] != "confirmed":
        return None

    paid_at = contribution.get("paid_at")
    due_date = contribution.get("due_date")
    if paid_at and due_date and paid_at <= due_date:
        event_type = "on_time_payment"
        description = f"On-time contribution for round {contribution['round_number']}."
    else:
        event_type = "late_payment"
        description = f"Late contribution for round {contribution['round_number']}."

    return await record_reputation_event(
        conn,
        user_id=str(contribution["member_id"]),
        group_id=str(contribution["group_id"]),
        event_type=event_type,
        description=description,
    )


async def apply_default_reputation(conn, *, group_id: str, defaulter_id: str, guarantor_id: str | None = None) -> None:
    await record_reputation_event(
        conn,
        user_id=defaulter_id,
        group_id=group_id,
        event_type="default",
        description="Defaulted on a group contribution.",
    )
    if guarantor_id:
        await record_reputation_event(
            conn,
            user_id=guarantor_id,
            group_id=group_id,
            event_type="invitee_defaulted",
            description="An invited member defaulted on a group contribution.",
        )


async def apply_cycle_completion_reputation(conn, group_id: str) -> None:
    members = await conn.fetch(
        """
        SELECT user_id, invited_by
        FROM group_members
        WHERE group_id = $1
          AND status = 'active'
        """,
        group_id,
    )

    for member in members:
        await record_reputation_event(
            conn,
            user_id=str(member["user_id"]),
            group_id=group_id,
            event_type="cycle_completed",
            description="Completed a full group cycle.",
        )

        if member["invited_by"]:
            await record_reputation_event(
                conn,
                user_id=str(member["invited_by"]),
                group_id=group_id,
                event_type="successful_invite",
                description="Invited a member who completed a full cycle.",
            )
