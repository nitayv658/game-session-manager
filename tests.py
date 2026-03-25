"""
Game Session Manager — Verification Test Suite
===============================================

Runs four independent validation cycles against a live stack
(docker compose up --build -d).

Prerequisites (host):
    pip install -r requirements-test.txt

Run:
    python tests.py
"""

import asyncio
import base64
import json
import subprocess
import sys
import time

import httpx
import redis

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_URL = "http://localhost:8000"
REDIS_HOST = "localhost"
REDIS_PORT = 6379

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def login(user_id: str) -> str:
    """POST /login and return the raw JWT string."""
    resp = httpx.post(f"{BASE_URL}/login", json={"user_id": user_id})
    resp.raise_for_status()
    return resp.json()["access_token"]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def wait_for_api(timeout: int = 20) -> None:
    """Block until the API responds to GET /docs or timeout is reached."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            httpx.get(f"{BASE_URL}/docs", timeout=2)
            return
        except (httpx.ConnectError, httpx.ReadTimeout):
            time.sleep(1)
    raise RuntimeError(f"API did not become reachable within {timeout}s")


# ---------------------------------------------------------------------------
# Cycle 1 — Stateless Test
# ---------------------------------------------------------------------------


def test_cycle_1_stateless() -> None:
    """
    Prove that player state survives a full API container restart.

    The app process holds zero in-memory state, so restarting it must have
    no effect on data that was already committed to Redis.
    """
    print("\n[Cycle 1] Stateless Test")

    user_id = "player_stateless_001"
    token = login(user_id)

    original_state = {
        "hp": 75,
        "location": {"x": 10.5, "y": 20.3},
        "inventory": ["sword", "shield"],
    }

    # Write state before restart
    resp = httpx.post(
        f"{BASE_URL}/update-state",
        json=original_state,
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, f"update-state failed: {resp.text}"
    print(f"  Written:  {original_state}")

    # Restart the API container (Redis container is left running)
    print("  Restarting 'api' container via docker compose …")
    subprocess.run(
        ["docker", "compose", "restart", "api"],
        check=True,
        capture_output=True,
    )

    # Wait for the process to be ready again
    wait_for_api(timeout=30)
    print("  API is back up.")

    # Read state after restart — same JWT, same Redis key
    resp = httpx.get(f"{BASE_URL}/get-state", headers=auth_headers(token))
    assert resp.status_code == 200, f"get-state failed after restart: {resp.text}"

    retrieved = resp.json()
    assert retrieved["hp"] == 75, f"HP mismatch: {retrieved}"
    assert retrieved["inventory"] == ["sword", "shield"], f"Inventory mismatch: {retrieved}"
    print(f"  Retrieved: {retrieved}")
    print("  PASS  — data persisted across container restart.\n")


# ---------------------------------------------------------------------------
# Cycle 2 — JWT Tamper Test
# ---------------------------------------------------------------------------


def test_cycle_2_tamper() -> None:
    """
    Modify the JWT payload without re-signing and assert a 401 response.

    A JWT consists of three base64url-encoded segments separated by dots:
        <header>.<payload>.<signature>

    Changing any byte in <payload> invalidates the HMAC signature.  The
    server must detect this and refuse the request.
    """
    print("[Cycle 2] JWT Tamper Test")

    user_id = "player_tamper_002"
    token = login(user_id)
    header_b64, payload_b64, signature_b64 = token.split(".")

    # Decode payload (base64url — pad to a multiple of 4)
    padding = "=" * (-len(payload_b64) % 4)
    original_payload = json.loads(base64.urlsafe_b64decode(payload_b64 + padding))
    print(f"  Original payload : {original_payload}")

    # Tamper: escalate to a different user_id
    original_payload["user_id"] = "hacked_admin"
    tampered_payload_b64 = (
        base64.urlsafe_b64encode(json.dumps(original_payload).encode())
        .rstrip(b"=")
        .decode()
    )
    print(f"  Tampered payload : {original_payload}")

    # Reassemble with the *original* signature (now invalid for the new payload)
    tampered_token = f"{header_b64}.{tampered_payload_b64}.{signature_b64}"

    resp = httpx.get(
        f"{BASE_URL}/get-state",
        headers={"Authorization": f"Bearer {tampered_token}"},
    )
    assert resp.status_code == 401, (
        f"Expected 401 Unauthorized, got {resp.status_code}: {resp.text}"
    )
    detail = resp.json().get("detail", "")
    assert any(kw in detail.lower() for kw in ("invalid", "tampered", "signature")), (
        f"Expected 'invalid/tampered/signature' in detail, got: {detail!r}"
    )
    print(f"  Server responded 401: {detail!r}")
    print("  PASS  — JWT tampering correctly rejected.\n")


# ---------------------------------------------------------------------------
# Cycle 3 — Expiration Test
# ---------------------------------------------------------------------------


def test_cycle_3_expiration() -> None:
    """
    Override the Redis TTL to 5 seconds via a direct client connection,
    then verify the session disappears after the TTL elapses.

    The API server is not involved in changing the TTL; we use the sync
    Redis client so the test does not depend on any special test endpoint.
    """
    print("[Cycle 3] Expiration Test")

    user_id = "player_expiry_003"
    token = login(user_id)
    redis_key = f"player_session:{user_id}"

    # Write with normal TTL (3600 s)
    resp = httpx.post(
        f"{BASE_URL}/update-state",
        json={"hp": 50, "location": {"x": 0.0, "y": 0.0}, "inventory": []},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, f"update-state failed: {resp.text}"

    # Override TTL to 5 s directly via Redis client
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    r.expire(redis_key, 5)
    current_ttl = r.ttl(redis_key)
    assert 0 < current_ttl <= 5, f"Unexpected TTL after override: {current_ttl}"
    print(f"  TTL overridden to 5 s (current Redis TTL: {current_ttl} s)")

    # Key should still be accessible immediately
    resp = httpx.get(f"{BASE_URL}/get-state", headers=auth_headers(token))
    assert resp.status_code == 200, "Expected 200 while key is still alive"
    print("  Session accessible before expiry — OK")

    print("  Waiting 6 s for TTL to elapse …")
    time.sleep(6)

    # Key must now be gone
    resp = httpx.get(f"{BASE_URL}/get-state", headers=auth_headers(token))
    assert resp.status_code == 404, (
        f"Expected 404 after TTL expiry, got {resp.status_code}: {resp.text}"
    )
    print(f"  Session expired — server returned 404: {resp.json()['detail']!r}")
    print("  PASS  — session correctly expired after TTL.\n")


# ---------------------------------------------------------------------------
# Cycle 4 — Concurrency Test
# ---------------------------------------------------------------------------


async def test_cycle_4_concurrency() -> None:
    """
    Fire 10 concurrent POST /update-state requests through a single
    httpx.AsyncClient (which internally multiplexes over the connection pool).

    Goals:
    - Confirm the Redis async connection pool handles burst traffic without
      errors (no pool exhaustion, no race-condition crashes).
    - Confirm the final state is readable after all writes have settled.
    """
    print("[Cycle 4] Concurrency Test")

    user_id = "player_concurrent_004"

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=10) as client:
        # Authenticate
        login_resp = await client.post("/login", json={"user_id": user_id})
        login_resp.raise_for_status()
        token = login_resp.json()["access_token"]
        headers = auth_headers(token)

        # Launch 10 concurrent writes — each with a distinct HP value
        async def update(i: int) -> int:
            resp = await client.post(
                "/update-state",
                json={"hp": i, "location": {"x": float(i), "y": float(i)}, "inventory": [f"item_{i}"]},
                headers=headers,
            )
            assert resp.status_code == 200, f"Update {i} failed: {resp.text}"
            return resp.status_code

        print("  Dispatching 10 concurrent POST /update-state requests …")
        status_codes = await asyncio.gather(*[update(i) for i in range(10)])
        assert all(s == 200 for s in status_codes), f"Non-200 responses: {status_codes}"
        print(f"  All responses: {status_codes}")

        # The final read must succeed regardless of which write won the race
        final_resp = await client.get("/get-state", headers=headers)
        assert final_resp.status_code == 200, f"get-state failed: {final_resp.text}"
        final_state = final_resp.json()
        print(f"  Final state (last writer wins): hp={final_state['hp']}, "
              f"inventory={final_state['inventory']}")

    print("  PASS  — connection pool stable under concurrent load.\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    print("=" * 60)
    print(" Game Session Manager — Verification Test Suite")
    print("=" * 60)

    print("\nWaiting for API to be reachable …")
    try:
        wait_for_api(timeout=15)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        print("Make sure the stack is running:  docker compose up --build -d")
        sys.exit(1)
    print("API is up.\n")

    failures: list[str] = []

    for cycle_fn in [
        test_cycle_1_stateless,
        test_cycle_2_tamper,
        test_cycle_3_expiration,
    ]:
        try:
            cycle_fn()
        except AssertionError as exc:
            name = cycle_fn.__name__
            print(f"  FAIL  — {name}: {exc}\n")
            failures.append(name)

    try:
        asyncio.run(test_cycle_4_concurrency())
    except AssertionError as exc:
        print(f"  FAIL  — test_cycle_4_concurrency: {exc}\n")
        failures.append("test_cycle_4_concurrency")

    print("=" * 60)
    if failures:
        print(f"FAILED cycles: {', '.join(failures)}")
        sys.exit(1)
    else:
        print("All 4 verification cycles passed!")
    print("=" * 60)


if __name__ == "__main__":
    main()
