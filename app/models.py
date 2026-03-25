"""
Pydantic request / response models.

Kept in one place so every router imports the same schema definitions
and there is a single source of truth for payload shapes.
"""

from typing import Any, Dict, List

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class PlayerState(BaseModel):
    hp: int = Field(default=100, ge=0, le=1000)
    location: Dict[str, float] = Field(default_factory=lambda: {"x": 0.0, "y": 0.0})
    inventory: List[Any] = Field(default_factory=list)


class UpdateResponse(BaseModel):
    status: str
    user_id: str
    ttl: int
