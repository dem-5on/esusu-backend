import logging
from asyncpg import Pool
from app.schemas.user import LinkPayoutMethodRequest
from app.services.auth_service import normalise_phone_number

logger = logging.getLogger(__name__)


def _linked_response(message: str, row: dict) -> dict:
    return {
        "success": True,
        "message": message,
        "payout_method_type": row.get("payout_method_type"),
        "momo_number": row.get("momo_number"),
        "momo_provider": row.get("momo_provider"),
        "bank_id": row.get("bank_id"),
        "bank_account_name": row.get("bank_account_name"),
        "bank_account_number": row.get("bank_account_number"),
    }

async def link_payout_method(pool: Pool, user_id: str, payload: LinkPayoutMethodRequest):
    """
    Updates the user's payout method details in the database.
    """
    if payload.link_type == "momo":
        if not payload.momo_number or not payload.momo_provider:
            raise ValueError("momo_number and momo_provider are required for MoMo linking.")
        if len(payload.momo_number) < 9:
            raise ValueError("Enter a valid mobile money number.")

        momo_number = normalise_phone_number(payload.momo_number)
        
        query = """
            UPDATE users 
            SET payout_method_type = 'momo',
                momo_number = $1,
                momo_provider = $2,
                bank_id = NULL,
                bank_account_name = NULL,
                bank_account_number = NULL,
                updated_at = NOW()
            WHERE id = $3
            RETURNING payout_method_type, momo_number, momo_provider,
                      bank_id, bank_account_name, bank_account_number
        """
        async with pool.acquire() as conn:
            row = await conn.fetchrow(query, momo_number, payload.momo_provider, user_id)
            
    elif payload.link_type == "bank":
        if not payload.bank_id or not payload.bank_account_name or not payload.bank_account_number:
            raise ValueError("bank_id, bank_account_name, and bank_account_number are required for Bank linking.")
        if len(payload.bank_account_number) < 6:
            raise ValueError("Enter a valid bank account number.")
            
        query = """
            UPDATE users 
            SET payout_method_type = 'bank',
                bank_id = $1,
                bank_account_name = $2,
                bank_account_number = $3,
                momo_number = NULL,
                momo_provider = NULL,
                updated_at = NOW()
            WHERE id = $4
            RETURNING payout_method_type, momo_number, momo_provider,
                      bank_id, bank_account_name, bank_account_number
        """
        async with pool.acquire() as conn:
            row = await conn.fetchrow(query, payload.bank_id, payload.bank_account_name, payload.bank_account_number, user_id)
            
    else:
        raise ValueError("Invalid link_type provided.")

    if not row:
        raise ValueError("User not found.")
    
    return _linked_response("Payout method linked successfully.", dict(row))

async def unlink_payout_method(pool: Pool, user_id: str):
    """
    Removes the user's payout method details from the database.
    """
    query = """
        UPDATE users 
        SET payout_method_type = NULL,
            momo_number = NULL,
            momo_provider = NULL,
            bank_id = NULL,
            bank_account_name = NULL,
            bank_account_number = NULL,
            updated_at = NOW()
        WHERE id = $1
    """
    async with pool.acquire() as conn:
        result = await conn.execute(query, user_id)
        
    if result == "UPDATE 0":
        raise ValueError("User not found.")
        
    return {"success": True, "message": "Payout method unlinked successfully."}

async def update_profile(pool: Pool, supabase_admin, user_id: str, payload: dict):
    """
    Updates the user's profile details in the database and Supabase Auth.
    """
    from app.services.auth_service import normalise_phone_number
    
    # Normalise numbers
    normalised_phone = normalise_phone_number(payload.get("phone", ""))
    normalised_whatsapp = normalise_phone_number(payload.get("whatsapp", ""))
    
    # 1. Update public.users
    query = """
        UPDATE users 
        SET full_name = $1,
            email = $2,
            phone_number = $3,
            whatsapp_number = $4,
            avatar_url = $5,
            updated_at = NOW()
        WHERE id = $6
    """
    async with pool.acquire() as conn:
        await conn.execute(
            query, 
            payload.get("full_name"), 
            payload.get("email"), 
            normalised_phone, 
            normalised_whatsapp, 
            payload.get("avatar_url"),
            user_id
        )
        
    # 2. Update Supabase Auth (email and phone, and metadata)
    try:
        supabase_admin.auth.admin.update_user_by_id(
            user_id,
            {
                "email": payload.get("email"),
                "phone": normalised_phone,
                "user_metadata": {
                    "full_name": payload.get("full_name"),
                    "phone": normalised_phone,
                    "whatsapp": normalised_whatsapp,
                    "avatar_url": payload.get("avatar_url")
                }
            }
        )
    except Exception as e:
        logger.error("[update_profile] Supabase Auth update failed: %s", e)
        # Even if Auth update fails (e.g. duplicate email), we might want to throw or handle it.
        # But we'll raise it so the route can catch it.
        raise ValueError(f"Failed to update authentication details: {str(e)}")

    return {"success": True, "message": "Profile updated successfully."}
