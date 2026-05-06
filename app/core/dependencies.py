from typing import Dict, Any, Optional
from fastapi import Depends, HTTPException, status, Request
from app.core.security import verify_supabase_token
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import logging

logger = logging.getLogger(__name__)
security = HTTPBearer(auto_error=False)

async def get_current_user_payload(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)
) -> Dict[str, Any]:
    """
    Extracts the token from the HttpOnly cookie (or header fallback),
    verifies it, and returns the payload.
    """
    token = request.cookies.get("access_token")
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
        
    payload = verify_supabase_token(token)
    return payload
