"""
Redis connection pool.

A single pool instance is created at module load-time and shared across
every request in the process.  redis.asyncio manages the underlying
async connections internally; max_connections caps concurrent commands.
"""

import redis.asyncio as aioredis

from app.config import REDIS_URL

redis_client: aioredis.Redis = aioredis.from_url(
    REDIS_URL,
    decode_responses=True,
    max_connections=50,
)
