# Game Session Manager

A stateless microservice for managing real-time player sessions, built with **FastAPI** and **Redis**.

The application process holds **zero per-user data**. All session state lives exclusively in Redis, so any number of API replicas can serve any request interchangeably.

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                    Client / Game                    │
└──────────────────────┬──────────────────────────────┘
                       │ HTTP + Bearer JWT
┌──────────────────────▼──────────────────────────────┐
│               FastAPI  (stateless)                  │
│                                                     │
│  POST /login        →  issue HS256 JWT              │
│  POST /update-state →  write  player_session:{id}   │
│  GET  /get-state    →  read   player_session:{id}   │
└──────────────────────┬──────────────────────────────┘
                       │ redis.asyncio  (pool ×50)
┌──────────────────────▼──────────────────────────────┐
│                     Redis                           │
│         player_session:{user_id}  TTL 3600 s        │
└─────────────────────────────────────────────────────┘
```

### Package layout

```
gaming/
├── app/
│   ├── config.py          # Environment variable configuration
│   ├── models.py          # Pydantic request / response schemas
│   ├── db.py              # Async Redis connection pool (shared singleton)
│   ├── deps.py            # JWT verification FastAPI dependency
│   ├── main.py            # FastAPI factory + router registration
│   └── routers/
│       ├── auth.py        # POST /login
│       └── session.py     # POST /update-state  |  GET /get-state
├── Dockerfile             # Multi-stage build (python:3.12-slim, non-root)
├── docker-compose.yml     # API + Redis services
├── requirements.txt       # Runtime dependencies
├── requirements-test.txt  # Test-only dependencies
└── tests.py               # 4-cycle verification suite
```

---

## API Reference

### `POST /login`

Issues a signed JWT (JWS / HS256) for the given `user_id`.

**Request**
```json
{ "user_id": "player_1" }
```

**Response `200`**
```json
{ "access_token": "<jwt>", "token_type": "bearer" }
```

---

### `POST /update-state`

Writes player state to Redis. Resets the 3600 s TTL on every call.

**Headers** — `Authorization: Bearer <jwt>`

**Request**
```json
{
  "hp": 95,
  "location": { "x": 3.2, "y": 7.1 },
  "inventory": ["axe", "potion"]
}
```

**Response `200`**
```json
{ "status": "updated", "user_id": "player_1", "ttl": 3600 }
```

**Response `401`** — missing, expired, or tampered JWT.

---

### `GET /get-state`

Reads the current player state from Redis.

**Headers** — `Authorization: Bearer <jwt>`

**Response `200`**
```json
{
  "hp": 95,
  "location": { "x": 3.2, "y": 7.1 },
  "inventory": ["axe", "potion"]
}
```

**Response `401`** — invalid JWT.
**Response `404`** — session not found or TTL expired.

---

## Getting Started

### With Docker (recommended)

```bash
docker compose up --build
```

The API is reachable at `http://localhost:8000`.
Interactive docs: `http://localhost:8000/docs`

### Without Docker (local dev)

**Prerequisites:** Python 3.9+, Redis running on `localhost:6379`

```bash
# Install runtime dependencies
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Start Redis (macOS example)
redis-server --daemonize yes

# Run the API
REDIS_URL=redis://localhost:6379 \
SECRET_KEY=your-secret-key \
uvicorn app.main:app --reload
```

---

## Configuration

All values are controlled via environment variables.

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | *(insecure default)* | HMAC secret for JWT signing — **change in production** |
| `SESSION_TTL` | `3600` | Redis key TTL in seconds |
| `REDIS_URL` | `redis://redis:6379` | Redis connection URL |

---

## Testing

Install test dependencies:

```bash
pip install -r requirements-test.txt
```

Start the stack, then run the full suite:

```bash
docker compose up --build -d
python tests.py
```

### Verification cycles

| Cycle | What it tests |
|---|---|
| **1 — Stateless** | Writes state → restarts the API container → reads state back. Proves the server holds no in-memory user data. |
| **2 — JWT Tamper** | Decodes a valid JWT, changes `user_id`, reassembles with the original signature. Expects **401**. |
| **3 — Expiration** | Overrides the Redis TTL to 5 s via a direct client connection, waits 6 s, expects **404**. |
| **4 — Concurrency** | Fires 10 simultaneous `POST /update-state` calls with `asyncio.gather`. Asserts all return **200** and the pool stays stable. |

---

## Security Notes

- JWTs are signed with **HS256** and validated on every protected request. Any payload modification invalidates the signature and results in a `401`.
- The Redis key format `player_session:{user_id}` keeps sessions isolated per user.
- The Docker image runs as a **non-root user** (`appuser`).
- Rotate `SECRET_KEY` via the environment variable — never commit the real value.

---

## Scaling

Because the API is fully stateless, horizontal scaling requires only adjusting the replica count:

```bash
docker compose up --scale api=4
```

All replicas share the same Redis instance and serve any request without coordination.
