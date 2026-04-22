"""
pipeline/instagram_pool.py — Instagram Account Pool Manager (T8)
=================================================================
Manages a pool of 2–3 dedicated throwaway Instagram accounts used for
Instaloader authentication. Tracks per-account status, rotates on 429,
and enforces randomised delays between requests.

Why a pool?
  Instagram aggressively rate-limits scraping. A single account gets
  blocked quickly. By rotating across 2–3 accounts with randomised
  cooldown periods and inter-request delays, we can sustain low-volume
  extraction without being permanently banned.

Redis key layout (one hash per account):
    instagram_pool:account:{username}
    {
        "username":        "throwaway_1",
        "session_file":    "/secrets/instaloader_session_1",
        "status":          "active",      # active | cooling_down
        "cooldown_until":  null,          # ISO timestamp or null
        "requests_today":  "42",
        "last_used":       "2026-03-19T10:23:00Z"
    }

Usage:
    pool = InstagramAccountPool(redis_client)
    account = await pool.get_next_available()
    if account is None:
        raise RateLimitError("All Instagram accounts are cooling down")
    try:
        # ... use account ...
    except SomeInstagramRateLimitException:
        await pool.mark_cooling(account.username)
    finally:
        await pool.release(account.username)
"""

from __future__ import annotations

import json
import logging
import os
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

# Redis key namespace
_KEY_PREFIX = "instagram_pool:account"


# ---------------------------------------------------------------------------
# AccountRecord dataclass
# ---------------------------------------------------------------------------

@dataclass
class AccountRecord:
    """Represents a single Instagram throwaway account in the pool.

    Attributes:
        username:       Instagram username of the throwaway account.
        session_file:   Absolute path to the saved Instaloader session file.
        status:         "active" or "cooling_down".
        cooldown_until: When the account becomes available again (UTC).
        requests_today: Approximate request counter (reset manually).
        last_used:      Timestamp of the last request using this account.
    """

    username: str
    session_file: str
    status: str = "active"
    cooldown_until: datetime | None = None
    requests_today: int = 0
    last_used: datetime | None = None

    @property
    def is_available(self) -> bool:
        """True if this account can be used right now.

        An account is available when:
          - status is "active", OR
          - status is "cooling_down" but the cooldown period has elapsed.
        """
        if self.status == "active":
            return True
        if self.status == "cooling_down" and self.cooldown_until:
            return datetime.now(tz=timezone.utc) >= self.cooldown_until
        return False


# ---------------------------------------------------------------------------
# RandomisedRateController — Instaloader rate-limit override
# ---------------------------------------------------------------------------

class RandomisedRateController:
    """Drop-in replacement for Instaloader's default RateController.

    Adds a random 15–30 second sleep between every Instaloader request
    to mimic human browsing behaviour and reduce detection risk.

    Usage (inside an extractor):
        loader = instaloader.Instaloader()
        loader.context._rate_controller = RandomisedRateController(loader.context)
    """

    def __init__(
        self,
        context: "object",
        min_delay: float = 15.0,
        max_delay: float = 30.0,
    ) -> None:
        """
        Args:
            context:   The Instaloader context object (passed through).
            min_delay: Minimum seconds to sleep between requests.
            max_delay: Maximum seconds to sleep between requests.
        """
        self._context = context
        self.min_delay = min_delay
        self.max_delay = max_delay

    def sleep(self, secs: float) -> None:  # noqa: ARG002
        """Override Instaloader's sleep with a randomised delay.

        The ``secs`` parameter from Instaloader is ignored — we always use
        our randomised range to avoid predictable patterns.

        Args:
            secs: Original delay requested by Instaloader (ignored).
        """
        delay = random.uniform(self.min_delay, self.max_delay)
        logger.debug("Instaloader rate-limit sleep: %.1fs", delay)
        time.sleep(delay)  # sync sleep — Instaloader is synchronous

    def count_per_sliding_window(self, query_type: str) -> int:  # noqa: ARG002
        """Return a conservative request count limit per sliding window.

        Args:
            query_type: Instaloader query type identifier (not used).

        Returns:
            Conservative limit to prevent fast sequential hammering.
        """
        return 5  # very conservative — 5 requests per sliding window


# ---------------------------------------------------------------------------
# InstagramAccountPool
# ---------------------------------------------------------------------------

class InstagramAccountPool:
    """Manages the pool of Instagram throwaway accounts.

    Accounts are stored in Redis. The pool is initialised from environment
    variables at Celery worker startup via ``initialise_from_env()``.

    Thread-safety: Redis operations are atomic. The pool is safe for use
    across concurrent Celery tasks.

    Args:
        redis_client: An aioredis (or redis.asyncio) client instance.
        cooldown_min_minutes: Minimum cooldown duration on 429.
        cooldown_max_minutes: Maximum cooldown duration on 429.
    """

    def __init__(
        self,
        redis_client: "object",
        cooldown_min_minutes: int = 20,
        cooldown_max_minutes: int = 30,
    ) -> None:
        self._redis = redis_client
        self.cooldown_min = cooldown_min_minutes
        self.cooldown_max = cooldown_max_minutes
        self.logger = logging.getLogger(__name__)

    # ------------------------------------------------------------------
    # Pool initialisation
    # ------------------------------------------------------------------

    async def initialise_from_env(self) -> None:
        """Seed the Redis pool from environment variables on worker startup.

        Reads INSTAGRAM_ACCOUNT_N_USERNAME and INSTAGRAM_ACCOUNT_N_SESSION_FILE
        for N = 1, 2, 3 and upserts each account into Redis.

        Existing records are preserved (``keepttl`` / merge strategy) so that
        cooldown state is not lost on worker restart.

        Example .env:
            INSTAGRAM_ACCOUNT_1_USERNAME=throwaway_1
            INSTAGRAM_ACCOUNT_1_SESSION_FILE=/secrets/instaloader_session_1
        """
        for i in range(1, 4):  # accounts 1, 2, 3
            username = os.environ.get(f"INSTAGRAM_ACCOUNT_{i}_USERNAME")
            session_file = os.environ.get(f"INSTAGRAM_ACCOUNT_{i}_SESSION_FILE")

            if not username or not session_file:
                continue  # slot not configured

            key = f"{_KEY_PREFIX}:{username}"
            existing = await self._redis.hgetall(key)

            if not existing:
                # First-time insert — start as active
                record = {
                    "username": username,
                    "session_file": session_file,
                    "status": "active",
                    "cooldown_until": "",
                    "requests_today": "0",
                    "last_used": "",
                }
                await self._redis.hset(key, mapping=record)
                self.logger.info("Instagram account pool: registered %s", username)
            else:
                # Update session file path in case it changed, preserve status
                await self._redis.hset(key, "session_file", session_file)
                self.logger.debug("Instagram account pool: refreshed %s", username)

    # ------------------------------------------------------------------
    # Account retrieval
    # ------------------------------------------------------------------

    async def get_next_available(self) -> AccountRecord | None:
        """Return the next account that is ready to use.

        Iterates accounts in registration order. Returns the first one whose
        ``is_available`` is True. If all accounts are cooling down, returns
        None — the caller must re-enqueue the job rather than crash.

        Returns:
            An ``AccountRecord`` ready to use, or None if all are cooling down.
        """
        for i in range(1, 4):
            username = os.environ.get(f"INSTAGRAM_ACCOUNT_{i}_USERNAME")
            if not username:
                continue

            record = await self._get_account(username)
            if record and record.is_available:
                self.logger.debug("Instagram pool: selected account %s", username)
                return record

        self.logger.warning("Instagram pool: all accounts are cooling down")
        return None

    async def _get_account(self, username: str) -> AccountRecord | None:
        """Fetch a single account record from Redis.

        Args:
            username: The Instagram username to look up.

        Returns:
            Populated AccountRecord, or None if the account is not in the pool.
        """
        key = f"{_KEY_PREFIX}:{username}"
        data = await self._redis.hgetall(key)
        if not data:
            return None

        # Decode bytes keys/values (redis-py returns bytes by default)
        decoded = {
            k.decode() if isinstance(k, bytes) else k:
            v.decode() if isinstance(v, bytes) else v
            for k, v in data.items()
        }

        cooldown_until = None
        if decoded.get("cooldown_until"):
            try:
                cooldown_until = datetime.fromisoformat(decoded["cooldown_until"])
            except ValueError:
                pass

        last_used = None
        if decoded.get("last_used"):
            try:
                last_used = datetime.fromisoformat(decoded["last_used"])
            except ValueError:
                pass

        return AccountRecord(
            username=decoded.get("username", username),
            session_file=decoded.get("session_file", ""),
            status=decoded.get("status", "active"),
            cooldown_until=cooldown_until,
            requests_today=int(decoded.get("requests_today", "0")),
            last_used=last_used,
        )

    # ------------------------------------------------------------------
    # Account state mutations
    # ------------------------------------------------------------------

    async def mark_cooling(self, username: str) -> None:
        """Mark an account as cooling down after a 429 response.

        Cooldown duration is randomised between ``cooldown_min`` and
        ``cooldown_max`` minutes to avoid predictable retry patterns.

        Args:
            username: The account that hit the rate limit.
        """
        minutes = random.randint(self.cooldown_min, self.cooldown_max)
        cooldown_until = datetime.now(tz=timezone.utc) + timedelta(minutes=minutes)

        key = f"{_KEY_PREFIX}:{username}"
        await self._redis.hset(key, mapping={
            "status": "cooling_down",
            "cooldown_until": cooldown_until.isoformat(),
        })
        self.logger.warning(
            "Instagram account %s marked as cooling_down for %d minutes (until %s)",
            username, minutes, cooldown_until.isoformat(),
        )

    async def release(self, username: str) -> None:
        """Update the last_used timestamp and increment the request counter.

        Called after a successful extraction (in a finally block).

        Args:
            username: The account that was used.
        """
        key = f"{_KEY_PREFIX}:{username}"
        # Re-check cooldown status — might have auto-expired while we were working
        record = await self._get_account(username)
        if record and record.is_available and record.status == "cooling_down":
            # Auto-clear expired cooldown
            await self._redis.hset(key, mapping={
                "status": "active",
                "cooldown_until": "",
            })

        # Increment usage counter and update last_used timestamp
        await self._redis.hset(key, mapping={
            "last_used": datetime.now(tz=timezone.utc).isoformat(),
        })
        await self._redis.hincrby(key, "requests_today", 1)

    # ------------------------------------------------------------------
    # Admin / observability
    # ------------------------------------------------------------------

    async def get_pool_status(self) -> list[dict[str, object]]:
        """Return a snapshot of all account statuses.

        Used by the GET /internal/instagram-pool/status admin endpoint.

        Returns:
            List of dicts with account status info (session_file omitted).
        """
        statuses = []
        for i in range(1, 4):
            username = os.environ.get(f"INSTAGRAM_ACCOUNT_{i}_USERNAME")
            if not username:
                continue
            record = await self._get_account(username)
            if record:
                statuses.append({
                    "username": record.username,
                    "status": record.status,
                    "is_available": record.is_available,
                    "cooldown_until": (
                        record.cooldown_until.isoformat() if record.cooldown_until else None
                    ),
                    "requests_today": record.requests_today,
                    "last_used": (
                        record.last_used.isoformat() if record.last_used else None
                    ),
                })
        return statuses

    async def check_session_health(self) -> list[dict[str, object]]:
        """Check that all session files exist on disk.

        Alerts if a session file is missing so ops can re-run setup.

        Returns:
            List of health check results per account.
        """
        results = []
        for i in range(1, 4):
            username = os.environ.get(f"INSTAGRAM_ACCOUNT_{i}_USERNAME")
            if not username:
                continue
            record = await self._get_account(username)
            if not record:
                continue

            file_exists = os.path.isfile(record.session_file)
            results.append({
                "username": record.username,
                "session_file": record.session_file,
                "file_exists": file_exists,
            })
            if not file_exists:
                self.logger.error(
                    "Instagram session file MISSING for account %s: %s",
                    username, record.session_file,
                )
        return results
