"""
FastAPI dependencies.

`verify_jwt` is injected into any endpoint that requires an authenticated
caller.  It decodes the Bearer token, validates the HMAC signature, and
returns the plain `user_id` string so route handlers never touch raw JWTs.
"""

from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.config import ALGORITHM, SECRET_KEY

security = HTTPBearer()


async def verify_jwt(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> str:
    """
    Decode and verify the Bearer JWT.  Any signature mismatch, expiry,
    or missing claim results in HTTP 401 — callers cannot distinguish
    between 'token not found' and 'token tampered'.
    """
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or tampered JWT: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id: Optional[str] = payload.get("user_id")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token is missing the required 'user_id' claim.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user_id
