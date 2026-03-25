"""
Session router — POST /update-state  |  GET /get-state.

All player state is stored in Redis under the key
``player_session:{user_id}`` with a sliding TTL (reset on every write).
The endpoints are stateless: no data lives inside this process.
"""

import json

from fastapi import APIRouter, Depends, HTTPException, status

from app.config import SESSION_TTL
from app.db import redis_client
from app.deps import verify_jwt
from app.models import PlayerState, UpdateResponse

router = APIRouter(tags=["session"])


@router.post(
    "/update-state",
    response_model=UpdateResponse,
    summary="Write player state to Redis",
)
async def update_state(
    state: PlayerState,
    user_id: str = Depends(verify_jwt),
) -> UpdateResponse:
    """
    Serialise player state to JSON and store it under
    ``player_session:{user_id}`` with TTL = SESSION_TTL seconds.
    Every write resets the TTL, keeping active sessions alive.
    """
    key = f"player_session:{user_id}"
    await redis_client.setex(key, SESSION_TTL, json.dumps(state.model_dump()))
    return UpdateResponse(status="updated", user_id=user_id, ttl=SESSION_TTL)


@router.get(
    "/get-state",
    response_model=PlayerState,
    summary="Read player state from Redis",
)
async def get_state(user_id: str = Depends(verify_jwt)) -> PlayerState:
    """
    Fetch the player state stored under ``player_session:{user_id}``.
    Returns 404 when the key does not exist (session never created or expired).
    """
    key = f"player_session:{user_id}"
    data = await redis_client.get(key)
    if data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found or expired.",
        )
    return PlayerState(**json.loads(data))
