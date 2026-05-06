import logging
from typing import Dict, Any

import jwt
from jwt import PyJWKClient
from fastapi import HTTPException, status

from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# JWKS client — caches the public keys from Supabase for ES256 verification.
# PyJWKClient handles caching + refresh automatically.
# ---------------------------------------------------------------------------
_JWKS_URL = f"{settings.SUPABASE_URL}/auth/v1/.well-known/jwks.json"
_jwks_client = PyJWKClient(_JWKS_URL, cache_keys=True)


def verify_supabase_token(token: str) -> Dict[str, Any]:
    """
    Verify a Supabase JWT locally using cryptographic signature verification.

    Supports two signing algorithms:
      - HS256  email/password login tokens — verified with SUPABASE_JWT_SECRET
      - ES256  Google OAuth tokens         — verified with the Supabase JWKS

    Why local verification instead of calling Supabase's get_user() API?
    - get_user() checks the session_id against Supabase's live sessions table.
      Google OAuth sessions are rotated quickly, so the session entry disappears
      soon after login, causing every /me call to return 401 even for valid JWTs.
    - Local verification only checks the cryptographic signature and expiry.
      As long as the token is not expired and the signature is valid, the user
      is authenticated — no Supabase network round-trip needed.
    """
    try:
        # Peek at the header to determine algorithm without verifying yet
        header = jwt.get_unverified_header(token)
        alg = header.get("alg", "HS256")

        if alg == "HS256":
            # ── Email / password tokens ──────────────────────────────────────
            payload = jwt.decode(
                token,
                settings.SUPABASE_JWT_SECRET,
                algorithms=["HS256"],
                audience="authenticated",
            )

        elif alg == "ES256":
            # ── Google OAuth tokens ──────────────────────────────────────────
            # PyJWKClient fetches + caches the JWKS from Supabase and selects
            # the correct public key by the 'kid' claim in the token header.
            signing_key = _jwks_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=["ES256"],
                audience="authenticated",
            )

        else:
            logger.warning("[verify_token] Unsupported algorithm: %s", alg)
            raise ValueError(f"Unsupported JWT algorithm: {alg}")

        user_id = payload.get("sub")
        email = payload.get("email", "")

        if not user_id:
            raise ValueError("Token missing 'sub' claim")

        logger.info("[verify_token] OK — user_id=%s alg=%s", user_id, alg)
        return {"sub": user_id, "email": email}

    except jwt.ExpiredSignatureError:
        logger.info("[verify_token] token expired")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    except jwt.InvalidAudienceError:
        logger.warning("[verify_token] invalid audience")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.warning(
            "[verify_token] verification failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
