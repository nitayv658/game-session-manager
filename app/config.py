"""
Centralised configuration.

All values are read from environment variables at import time so every
module that needs a setting simply imports from here — no repeated
os.getenv calls scattered across the codebase.
"""

import os

SECRET_KEY: str = os.getenv(
    "SECRET_KEY",
    "game-session-secret-key-CHANGE-in-production-min32ch!",
)
ALGORITHM: str = "HS256"
SESSION_TTL: int = int(os.getenv("SESSION_TTL", "3600"))  # seconds
REDIS_URL: str = os.getenv("REDIS_URL", "redis://redis:6379")
