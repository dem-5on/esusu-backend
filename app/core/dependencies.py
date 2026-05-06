from typing import Dict, Any, Optional

from fastapi import Depends, HTTPException, status, Request, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import logging
from supabase import create_client

from app.core.auth_session import (
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    clear_auth_cookies,
    set_auth_cookies,
)
from app.core.config import settings
from app.core.security import TokenExpiredError, verify_supabase_token
from app.services import auth_service

logger = logging.getLogger(__name__)
security = HTTPBearer(auto_error=False)

async def get_current_user_payload(
    request: Request,
    response: Response,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)
) -> Dict[str, Any]:
    """
    Extracts the token from the HttpOnly cookie (or header fallback),
    verifies it, and returns the payload.
    """
    token = request.cookies.get(ACCESS_COOKIE_NAME)
    logger.info("[auth_dep] cookie_keys=%s has_token=%s", list(request.cookies.keys()), bool(token))

    if not token and credentials:
        token = credentials.credentials
        logger.info("[auth_dep] using bearer header fallback")
        
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    try:
        return verify_supabase_token(token)
    except TokenExpiredError:
        refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
        if not refresh_token:
            clear_auth_cookies(response)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session expired. Please log in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        try:
            supabase_anon = create_client(settings.SUPABASE_URL, settings.SUPABASE_ANON_KEY)
            new_access_token, new_refresh_token = auth_service.refresh_user_session(
                supabase_anon, refresh_token
            )
            set_auth_cookies(response, new_access_token, new_refresh_token)
            return verify_supabase_token(new_access_token)
        except Exception as exc:
            logger.warning("[auth_dep] session refresh failed: %s", exc)
            clear_auth_cookies(response)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session expired. Please log in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
