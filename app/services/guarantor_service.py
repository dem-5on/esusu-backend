from decimal import Decimal, ROUND_HALF_UP

from asyncpg import Pool

from app.services import reputation_service


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


async def _require_group_member(conn, group_id: str, user_id: str) -> None:
    is_member = await conn.fetchval(
        "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2",
        group_id,
        user_id,
    )
    if not is_member:
        raise PermissionError("You must be a member of this group.")


async def _require_group_admin(conn, group_id: str, user_id: str) -> None:
    is_admin = await conn.fetchval(
        "SELECT 1 FROM groups WHERE id = $1 AND admin_id = $2",
        group_id,
        user_id,
    )
    if not is_admin:
        raise PermissionError("Only the group admin can manage guarantor debts.")


async def create_guarantor_debt(
    pool: Pool,
    group_id: str,
    admin_id: str,
    defaulter_id: str,
    amount: Decimal,
) -> dict:
    amount = _money(amount)

    async with pool.acquire() as conn:
        async with conn.transaction():
            await _require_group_admin(conn, group_id, admin_id)

            member = await conn.fetchrow(
                """
                SELECT user_id, invited_by
                FROM group_members
                WHERE group_id = $1 AND user_id = $2
                FOR UPDATE
                """,
                group_id,
                defaulter_id,
            )
            if not member:
                raise ValueError("Defaulter is not a member of this group.")
            if not member["invited_by"]:
                raise ValueError("This member has no guarantor in the invite chain.")

            debt = await conn.fetchrow(
                """
                INSERT INTO guarantor_debts (
                    group_id, guarantor_id, defaulter_id,
                    original_amount, remaining_amount, amount_recovered, status
                )
                VALUES ($1, $2, $3, $4, $4, 0, 'outstanding')
                RETURNING *
                """,
                group_id,
                member["invited_by"],
                defaulter_id,
                amount,
            )

            await conn.execute(
                """
                UPDATE group_members
                SET guarantor_debt = guarantor_debt + $3
                WHERE group_id = $1 AND user_id = $2
                """,
                group_id,
                member["invited_by"],
                amount,
            )

            await conn.execute(
                """
                UPDATE group_members
                SET status = 'defaulted'
                WHERE group_id = $1 AND user_id = $2
                """,
                group_id,
                defaulter_id,
            )

            await reputation_service.apply_default_reputation(
                conn,
                group_id=group_id,
                defaulter_id=defaulter_id,
                guarantor_id=str(member["invited_by"]),
            )

    return await get_guarantor_debt_by_id(pool, str(debt["id"]))


async def recover_guarantor_debt(conn, group_id: str, guarantor_id: str, amount: Decimal) -> Decimal:
    remaining_recovery = _money(amount)
    recovered = Decimal("0.00")
    if remaining_recovery <= 0:
        return recovered

    debts = await conn.fetch(
        """
        SELECT id, remaining_amount
        FROM guarantor_debts
        WHERE group_id = $1
          AND guarantor_id = $2
          AND status = 'outstanding'
          AND remaining_amount > 0
        ORDER BY created_at ASC
        FOR UPDATE
        """,
        group_id,
        guarantor_id,
    )

    for debt in debts:
        if remaining_recovery <= 0:
            break

        current_remaining = _money(debt["remaining_amount"])
        payment = min(current_remaining, remaining_recovery)
        next_remaining = _money(current_remaining - payment)
        next_status = "resolved" if next_remaining <= 0 else "outstanding"

        await conn.execute(
            """
            UPDATE guarantor_debts
            SET remaining_amount = $2,
                amount_recovered = amount_recovered + $3,
                status = $4,
                updated_at = NOW()
            WHERE id = $1
            """,
            debt["id"],
            next_remaining,
            payment,
            next_status,
        )

        recovered = _money(recovered + payment)
        remaining_recovery = _money(remaining_recovery - payment)

    return recovered


async def list_group_guarantor_debts(pool: Pool, group_id: str, user_id: str) -> list[dict]:
    async with pool.acquire() as conn:
        await _require_group_member(conn, group_id, user_id)
        rows = await conn.fetch(
            """
            SELECT gd.*,
                   guarantor.full_name AS guarantor_name,
                   defaulter.full_name AS defaulter_name
            FROM guarantor_debts gd
            JOIN users guarantor ON guarantor.id = gd.guarantor_id
            JOIN users defaulter ON defaulter.id = gd.defaulter_id
            WHERE gd.group_id = $1
            ORDER BY gd.created_at DESC
            """,
            group_id,
        )
    return [dict(row) for row in rows]


async def get_guarantor_debt_by_id(pool: Pool, debt_id: str) -> dict:
    async with pool.acquire() as conn:
        debt = await conn.fetchrow(
            """
            SELECT gd.*,
                   guarantor.full_name AS guarantor_name,
                   defaulter.full_name AS defaulter_name
            FROM guarantor_debts gd
            JOIN users guarantor ON guarantor.id = gd.guarantor_id
            JOIN users defaulter ON defaulter.id = gd.defaulter_id
            WHERE gd.id = $1
            """,
            debt_id,
        )
    if not debt:
        raise ValueError("Guarantor debt not found.")
    return dict(debt)
