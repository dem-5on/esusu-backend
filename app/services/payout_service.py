from decimal import Decimal, ROUND_HALF_UP

from asyncpg import Pool

from app.integrations.kotani_pay import KotaniOfframpRequest, KotaniPayClient
from app.services.notification_service import create_notification
from app.services import guarantor_service, reputation_service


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


async def get_next_payout(pool: Pool, group_id: str, user_id: str) -> dict:
    async with pool.acquire() as conn:
        await _require_group_member(conn, group_id, user_id)
        group = await conn.fetchrow(
            """
            SELECT id, contribution_amount, current_round, status
            FROM groups
            WHERE id = $1
            """,
            group_id,
        )
        if not group:
            raise ValueError("Group not found.")
        if group["status"] != "active":
            raise ValueError("This group is not active.")

        recipient = await conn.fetchrow(
            """
            SELECT gm.user_id, gm.payout_position, u.full_name
            FROM group_members gm
            JOIN users u ON u.id = gm.user_id
            WHERE gm.group_id = $1
              AND gm.status = 'active'
              AND gm.payout_position = $2
            """,
            group_id,
            group["current_round"],
        )
        if not recipient:
            raise ValueError("No payout recipient found for the current round.")

        required = await conn.fetchval(
            """
            SELECT COUNT(*)
            FROM group_members
            WHERE group_id = $1 AND status = 'active'
            """,
            group_id,
        )
        confirmed = await conn.fetchval(
            """
            SELECT COUNT(*)
            FROM contributions
            WHERE group_id = $1 AND round_number = $2 AND status = 'confirmed'
            """,
            group_id,
            group["current_round"],
        )

    required_count = required or 0
    confirmed_count = confirmed or 0
    return {
        "group_id": group["id"],
        "recipient_id": recipient["user_id"],
        "recipient_name": recipient["full_name"],
        "round_number": group["current_round"],
        "payout_position": recipient["payout_position"],
        "expected_gross_amount": _money(group["contribution_amount"]) * required_count,
        "confirmed_contributions": confirmed_count,
        "required_contributions": required_count,
        "ready": required_count > 0 and confirmed_count == required_count,
    }


async def release_round_payout(
    pool: Pool,
    group_id: str,
    admin_id: str,
    provider: KotaniPayClient | None = None,
) -> dict:
    provider = provider or KotaniPayClient()

    async with pool.acquire() as conn:
        group = await conn.fetchrow(
            """
            SELECT id, name, admin_id, contribution_amount, currency, current_round, status
            FROM groups
            WHERE id = $1
            """,
            group_id,
        )
        if not group:
            raise ValueError("Group not found.")
        if str(group["admin_id"]) != admin_id:
            raise PermissionError("Only the group admin can release payouts.")
        if group["status"] != "active":
            raise ValueError("This group is not active.")

        existing = await conn.fetchrow(
            """
            SELECT p.*, u.full_name AS recipient_name
            FROM payouts p
            JOIN users u ON u.id = p.recipient_id
            WHERE p.group_id = $1 AND p.round_number = $2
            """,
            group_id,
            group["current_round"],
        )
        if existing:
            return dict(existing)

        recipient = await conn.fetchrow(
            """
            SELECT gm.user_id, gm.payout_position, gm.guarantor_debt, gm.emergency_advance,
                   u.full_name, u.momo_number, u.momo_provider
            FROM group_members gm
            JOIN users u ON u.id = gm.user_id
            WHERE gm.group_id = $1
              AND gm.status = 'active'
              AND gm.payout_position = $2
            """,
            group_id,
            group["current_round"],
        )
        if not recipient:
            raise ValueError("No payout recipient found for the current round.")
        if not recipient["momo_number"] or not recipient["momo_provider"]:
            raise ValueError("The payout recipient has no linked MoMo account.")

        active_count = await conn.fetchval(
            """
            SELECT COUNT(*)
            FROM group_members
            WHERE group_id = $1 AND status = 'active'
            """,
            group_id,
        )
        contribution_totals = await conn.fetchrow(
            """
            SELECT COUNT(*) AS confirmed_count,
                   COALESCE(SUM(amount), 0) AS gross_amount
            FROM contributions
            WHERE group_id = $1 AND round_number = $2 AND status = 'confirmed'
            """,
            group_id,
            group["current_round"],
        )

    required_count = active_count or 0
    confirmed_count = contribution_totals["confirmed_count"] or 0
    if required_count == 0 or confirmed_count != required_count:
        raise ValueError("All active members must have confirmed contributions before payout release.")

    gross_amount = _money(contribution_totals["gross_amount"])
    platform_fee = Decimal("0.00")
    guarantor_deduction = min(_money(recipient["guarantor_debt"]), _money(gross_amount * Decimal("0.30")))
    emergency_deduction = _money(recipient["emergency_advance"])
    net_amount = _money(gross_amount - guarantor_deduction - emergency_deduction)
    if net_amount <= 0:
        raise ValueError("Payout net amount must be greater than zero.")

    provider_result = await provider.initiate_offramp(
        KotaniOfframpRequest(
            user_id=str(recipient["user_id"]),
            group_id=group_id,
            round_number=group["current_round"],
            momo_number=recipient["momo_number"],
            momo_provider=recipient["momo_provider"],
            amount=net_amount,
            currency=group["currency"] or "GHS",
        )
    )

    async with pool.acquire() as conn:
        payout = await conn.fetchrow(
            """
            INSERT INTO payouts (
                group_id, recipient_id, round_number,
                gross_amount, platform_fee_collected,
                guarantor_deduction, emergency_deduction, net_amount,
                momo_transaction_id, kotani_reference, status,
                released_at, delivered_at
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, NOW(), NOW())
            RETURNING *
            """,
            group_id,
            recipient["user_id"],
            group["current_round"],
            gross_amount,
            platform_fee,
            guarantor_deduction,
            emergency_deduction,
            net_amount,
            provider_result.momo_transaction_id,
            provider_result.reference,
            provider_result.status,
        )

        await conn.execute(
            """
            UPDATE group_members
            SET has_received_payout = true,
                payout_received_at = NOW(),
                guarantor_debt = GREATEST(guarantor_debt - $3, 0),
                emergency_advance = GREATEST(emergency_advance - $4, 0)
            WHERE group_id = $1 AND user_id = $2
            """,
            group_id,
            recipient["user_id"],
            guarantor_deduction,
            emergency_deduction,
        )

        if guarantor_deduction > 0:
            await guarantor_service.recover_guarantor_debt(
                conn,
                group_id,
                str(recipient["user_id"]),
                guarantor_deduction,
            )

        repayment_total = _money(guarantor_deduction + emergency_deduction)
        if repayment_total > 0:
            await conn.execute(
                """
                UPDATE groups
                SET emergency_fund_balance = emergency_fund_balance + $2,
                    updated_at = NOW()
                WHERE id = $1
                """,
                group_id,
                repayment_total,
            )

        if group["current_round"] >= required_count:
            await reputation_service.apply_cycle_completion_reputation(conn, group_id)
            await conn.execute(
                """
                UPDATE groups
                SET status = 'completed',
                    cycle_end_date = NOW(),
                    updated_at = NOW()
                WHERE id = $1
                """,
                group_id,
            )
        else:
            await conn.execute(
                """
                UPDATE groups
                SET current_round = current_round + 1,
                    updated_at = NOW()
                WHERE id = $1
                """,
                group_id,
            )

    result = dict(payout)
    result["recipient_name"] = recipient["full_name"]

    try:
        await create_notification(
            pool=pool,
            user_id=str(recipient["user_id"]),
            type="payout_released",
            title="Payout released",
            message=f"Your payout for '{group['name']}' has been sent.",
            metadata={"group_id": group_id, "round": group["current_round"], "amount": str(net_amount)},
        )
    except Exception:
        pass

    return result


async def get_group_payouts(pool: Pool, group_id: str, user_id: str) -> list[dict]:
    async with pool.acquire() as conn:
        await _require_group_member(conn, group_id, user_id)
        rows = await conn.fetch(
            """
            SELECT p.*, u.full_name AS recipient_name
            FROM payouts p
            JOIN users u ON u.id = p.recipient_id
            WHERE p.group_id = $1
            ORDER BY p.round_number DESC, p.created_at DESC
            """,
            group_id,
        )
    return [dict(row) for row in rows]


async def get_user_payouts(pool: Pool, user_id: str) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT p.*, u.full_name AS recipient_name
            FROM payouts p
            JOIN users u ON u.id = p.recipient_id
            WHERE p.recipient_id = $1
            ORDER BY p.created_at DESC
            """,
            user_id,
        )
    return [dict(row) for row in rows]
