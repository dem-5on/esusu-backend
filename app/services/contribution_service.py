from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from asyncpg import Pool

from app.core.config import settings
from app.integrations.kotani_pay import KotaniCollectionRequest, KotaniPayClient
from app.services import blockchain_service, reputation_service


def _blockchain_enabled() -> bool:
    return bool(settings.ENABLE_BLOCKCHAIN_SYNC)


def _contribution_fee_rate() -> Decimal:
    return Decimal(str(settings.CONTRIBUTION_TRANSACTION_FEE_RATE))


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _round_due_date(cycle_start_date: datetime | None, frequency: str, round_number: int) -> datetime:
    start = cycle_start_date or datetime.now(timezone.utc)
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)

    periods = max(round_number, 1)
    if frequency == "daily":
        return start + timedelta(days=periods)
    if frequency == "weekly":
        return start + timedelta(weeks=periods)
    if frequency == "monthly":
        return start + timedelta(days=30 * periods)
    raise ValueError("Unsupported group frequency.")


def _contribution_response(row: dict, provider_status: str, provider_message: str) -> dict:
    amount = _money(row["amount"])
    platform_fee = _money(row["platform_fee"])
    return {
        **row,
        "amount": amount,
        "platform_fee": platform_fee,
        "total_amount": amount + platform_fee,
        "provider_status": provider_status,
        "provider_message": provider_message,
    }


async def initiate_contribution(
    pool: Pool,
    group_id: str,
    user_id: str,
    provider: KotaniPayClient | None = None,
) -> dict:
    """
    Starts a contribution collection request for the authenticated member.
    The provider remains abstracted behind KotaniPayClient.
    """
    provider = provider or KotaniPayClient()

    async with pool.acquire() as conn:
        group = await conn.fetchrow(
            """
            SELECT id, name, contribution_amount, currency, frequency, status,
                   current_round, cycle_start_date
            FROM groups
            WHERE id = $1
            """,
            group_id,
        )
        if not group:
            raise ValueError("Group not found.")
        if group["status"] != "active":
            raise ValueError("Contributions can only be made after the cycle starts.")

        member = await conn.fetchrow(
            """
            SELECT user_id, status
            FROM group_members
            WHERE group_id = $1 AND user_id = $2
            """,
            group_id,
            user_id,
        )
        if not member:
            raise PermissionError("You must be a member of this group to contribute.")
        if member["status"] != "active":
            raise ValueError("Only active members can contribute.")

        user = await conn.fetchrow(
            """
            SELECT momo_number, momo_provider
            FROM users
            WHERE id = $1
            """,
            user_id,
        )
        if not user or not user["momo_number"] or not user["momo_provider"]:
            raise ValueError("Link a mobile money account before contributing.")

        round_number = group["current_round"] or 1
        existing = await conn.fetchrow(
            """
            SELECT *
            FROM contributions
            WHERE group_id = $1 AND member_id = $2 AND round_number = $3
            """,
            group_id,
            user_id,
            round_number,
        )
        if existing and existing["status"] in {"pending", "confirmed", "late"}:
            return _contribution_response(
                dict(existing),
                provider_status="existing",
                provider_message="Contribution request already exists for this round.",
            )

    amount = _money(group["contribution_amount"])
    platform_fee = _money(amount * _contribution_fee_rate())
    total_amount = amount + platform_fee
    due_date = _round_due_date(group["cycle_start_date"], group["frequency"], round_number)

    provider_result = await provider.initiate_collection(
        KotaniCollectionRequest(
            user_id=user_id,
            group_id=group_id,
            round_number=round_number,
            momo_number=user["momo_number"],
            momo_provider=user["momo_provider"],
            amount=total_amount,
            currency=group["currency"] or "GHS",
        )
    )

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO contributions (
                group_id, member_id, round_number, amount, platform_fee,
                momo_transaction_id, status, due_date
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            ON CONFLICT (group_id, member_id, round_number) DO UPDATE
            SET momo_transaction_id = EXCLUDED.momo_transaction_id,
                status = EXCLUDED.status,
                due_date = EXCLUDED.due_date
            WHERE contributions.status = 'failed'
            RETURNING *
            """,
            group_id,
            user_id,
            round_number,
            amount,
            platform_fee,
            provider_result.reference,
            provider_result.status,
            due_date,
        )

    if not row:
        raise ValueError("Contribution request already exists for this round.")

    return _contribution_response(dict(row), provider_result.status, provider_result.message)


async def get_group_contributions(pool: Pool, group_id: str, user_id: str) -> list[dict]:
    async with pool.acquire() as conn:
        is_member = await conn.fetchval(
            "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2",
            group_id,
            user_id,
        )
        if not is_member:
            raise PermissionError("You must be a member of this group to view contributions.")

        rows = await conn.fetch(
            """
            SELECT c.*, u.full_name AS member_name
            FROM contributions c
            JOIN users u ON u.id = c.member_id
            WHERE c.group_id = $1
            ORDER BY c.round_number DESC, c.created_at DESC
            """,
            group_id,
        )
    return [dict(row) for row in rows]


async def get_round_contributions(pool: Pool, group_id: str, user_id: str, round_number: int) -> list[dict]:
    if round_number < 1:
        raise ValueError("round_number must be greater than 0.")

    rows = await get_group_contributions(pool, group_id, user_id)
    return [row for row in rows if row["round_number"] == round_number]


async def get_user_contributions(pool: Pool, user_id: str) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT c.*, g.name AS group_name
            FROM contributions c
            JOIN groups g ON g.id = c.group_id
            WHERE c.member_id = $1
            ORDER BY c.created_at DESC
            """,
            user_id,
        )
    return [dict(row) for row in rows]


async def confirm_contribution_by_reference(
    pool: Pool,
    reference: str,
    *,
    status: str = "confirmed",
    celo_tx_hash: str | None = None,
) -> dict:
    """
    Marks a provider collection reference as confirmed or failed. This is the
    boundary used by Kotani on-ramp webhooks.
    """
    normalized_status = status.strip().lower()
    if normalized_status not in {"confirmed", "failed"}:
        raise ValueError("Contribution status must be confirmed or failed.")

    async with pool.acquire() as conn:
        async with conn.transaction():
            existing = await conn.fetchrow(
                """
                SELECT c.*, g.smart_contract_address
                FROM contributions c
                JOIN groups g ON g.id = c.group_id
                WHERE c.momo_transaction_id = $1
                FOR UPDATE
                """,
                reference,
            )
            if not existing:
                raise ValueError("Contribution reference not found.")

            row = await conn.fetchrow(
                """
                UPDATE contributions
                SET status = $1,
                    celo_tx_hash = COALESCE($2, celo_tx_hash),
                    paid_at = CASE WHEN $1 = 'confirmed' THEN COALESCE(paid_at, NOW()) ELSE paid_at END
                WHERE momo_transaction_id = $3
                RETURNING *
                """,
                normalized_status,
                celo_tx_hash,
                reference,
            )

            if existing["status"] != "confirmed" and normalized_status == "confirmed":
                await reputation_service.apply_contribution_reputation(conn, dict(row))

    if (
        _blockchain_enabled()
        and normalized_status == "confirmed"
        and not row["celo_tx_hash"]
        and existing["smart_contract_address"]
    ):
        service = blockchain_service.BlockchainService(pool=pool)
        token_amount = service.amount_to_token_units(row["amount"])
        await service.approve_stable_token(str(row["member_id"]), existing["smart_contract_address"], token_amount)
        tx = await service.contribute(str(row["member_id"]), existing["smart_contract_address"])
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE contributions
                SET celo_tx_hash = $2
                WHERE id = $1
                RETURNING *
                """,
                row["id"],
                tx.tx_hash,
            )

    return dict(row)
