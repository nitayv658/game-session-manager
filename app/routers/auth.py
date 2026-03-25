"""
Authentication router — POST /login.

Issues a signed JWT (JWS / HS256) containing the caller's user_id.
In production this endpoint would first verify credentials against a
user store before minting the token.
"""

from fastapi import APIRouter
from jose import jwt

from app.config import ALGORITHM, SECRET_KEY
from app.models import LoginRequest, LoginResponse

router = APIRouter(tags=["auth"])


@router.post("/login", response_model=LoginResponse, summary="Issue a signed JWT")
async def login(request: LoginRequest) -> LoginResponse:
    token = jwt.encode({"user_id": request.user_id}, SECRET_KEY, algorithm=ALGORITHM)
    return LoginResponse(access_token=token)
