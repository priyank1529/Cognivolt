"""
pipeline/twitter_pool.py — Twitter/X Account Pool Manager
==========================================================
Manages a pool of throwaway Twitter/X accounts used by twscrape.

Unlike Instagram (which uses separate session files per account),
twscrape stores all account sessions in a single SQLite database
(twscrape_accounts.db). This pool manager wraps that DB and adds
Redis-backed cooldown tracking on top of twscrape's own session
management.

Redis key layout:
    twitter_pool:account:{username}
    {
        "username":       "throwaway_tw_1",
        "email":          "throwaway1@example.com",
        "status":         "active",         # active | cooling_down
        "cooldown_until": null,
        "last_used":      "2026-03-19T10:00:00Z"
    }

IMPORTANT — twscrape version pinning:
    Twitter/X changes its internal GraphQL endpoints every 2–4 weeks.
    twscrape maintainers track these changes, but you must:
    1. Pin twscrape to a specific minor version in pyproject.toml.
    2. Monitor the twscrape GitHub for breaking change notices.
    3. Test before upgrading in production.

Usage:
    pool = TwitterAccountPool(redis_client)
    api = await pool.get_api()
    if api is None:
        raise RateLimitError("All Twitter accounts are cooling down")
    try:
        tweet = await api.tweet_details(tweet_id)
    except Exception:
        await pool.mark_cooling(username)
"""

from __future__ import annotations

import logging
import os
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

_KEY_PREFIX = "twitter_pool:account"


# ---------------------------------------------------------------------------
# TwitterAccountRecord
# ---------------------------------------------------------------------------

@dataclass
class TwitterAccountRecord:
    """Represents a single Twitter/X throwaway account.

    Attributes:
        username:       Twitter/X username.
        email:          Email address for the account.
        status:         "active" or "cooling_down".
        cooldown_until: When the account becomes available again (UTC).
        last_used:      Timestamp of the last request.
    """

    username: str
    email: str
    status: str = "active"
    cooldown_until: datetime | None = None
    last_used: datetime | None = None

    @property
    def is_available(self) -> bool:
        """True if this account can be used right now."""
        if self.status == "active":
            return True
        if self.status == "cooling_down" and self.cooldown_until:
            return datetime.now(tz=timezone.utc) >= self.cooldown_until
        return False


# ---------------------------------------------------------------------------
# TwitterAccountPool
# ---------------------------------------------------------------------------

class TwitterAccountPool:
    """Manages the pool of Twitter/X throwaway accounts.

    Wraps twscrape's account management with Redis-backed cooldown tracking.
    The twscrape ``API`` object manages the actual SQLite session DB
    (referenced via TWITTER_ACCOUNTS_DB env var).

    Args:
        redis_client:         An aioredis (or redis.asyncio) client.
        cooldown_minutes:     How long to cool down an account after a 429.
    """

    def __init__(
        self,
        redis_client: "object",
        cooldown_minutes: int = 15,
    ) -> None:
        self._redis = redis_client
        self.cooldown_minutes = cooldown_minutes
        self.logger = logging.getLogger(__name__)

    # ------------------------------------------------------------------
    # Pool initialisation
    # ------------------------------------------------------------------

    async def initialise_from_env(self) -> None:
        """Seed Redis pool metadata from environment variables.

        Reads TWITTER_ACCOUNT_N_USERNAME and TWITTER_ACCOUNT_N_EMAIL
        for N = 1, 2. Does NOT re-run twscrape login — accounts must
        be pre-configured via the ops/account-setup.md procedure.

        Example .env:
            TWITTER_ACCOUNT_1_USERNAME=throwaway_tw_1
            TWITTER_ACCOUNT_1_EMAIL=throwaway1@example.com
        """
        for i in range(1, 3):  # accounts 1, 2
            username = os.environ.get(f"TWITTER_ACCOUNT_{i}_USERNAME")
            email = os.environ.get(f"TWITTER_ACCOUNT_{i}_EMAIL", "")

            if not username:
                continue

            key = f"{_KEY_PREFIX}:{username}"
            existing = await self._redis.hgetall(key)

            if not existing:
                record = {
                    "username": username,
                    "email": email,
                    "status": "active",
                    "cooldown_until": "",
                    "last_used": "",
                }
                await self._redis.hset(key, mapping=record)
                self.logger.info("Twitter account pool: registered %s", username)
            else:
                self.logger.debug("Twitter account pool: already exists %s", username)

    # ------------------------------------------------------------------
    # twscrape API factory
    # ------------------------------------------------------------------

    async def get_api(self) -> "tuple[object, str] | None":
        """Return a ready-to-use twscrape API instance with an available account.

        Selects the first available account (not cooling down) and returns
        both the twscrape API and the selected username so the caller can
        call ``mark_cooling(username)`` on failure.

        Returns:
            (twscrape.API, username) tuple, or None if all accounts are cooling.

        Raises:
            ImportError: If twscrape is not installed.
        """
        try:
            import twscrape  # lazy import — not always installed
        except ImportError:
            raise ImportError(
                "twscrape is not installed. "
                "Run: pip install twscrape==<pinned_version>"
            )

        accounts_db = os.environ.get(
            "TWITTER_ACCOUNTS_DB", "/secrets/twscrape_accounts.db"
        )

        for i in range(1, 3):
            username = os.environ.get(f"TWITTER_ACCOUNT_{i}_USERNAME")
            if not username:
                continue

            record = await self._get_account(username)
            if record and record.is_available:
                self.logger.debug("Twitter pool: selected account %s", username)
                # twscrape manages session storage in the SQLite DB
                api = twscrape.API(accounts_db)
                return api, username

        self.logger.warning("Twitter pool: all accounts are cooling down")
        return None

    # ------------------------------------------------------------------
    # Account state helpers
    # ------------------------------------------------------------------

    async def _get_account(self, username: str) -> TwitterAccountRecord | None:
        """Fetch a single Twitter account record from Redis.

        Args:
            username: The Twitter username to look up.

        Returns:
            Populated TwitterAccountRecord, or None if not found.
        """
        key = f"{_KEY_PREFIX}:{username}"
        data = await self._redis.hgetall(key)
        if not data:
            return None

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

        return TwitterAccountRecord(
            username=decoded.get("username", username),
            email=decoded.get("email", ""),
            status=decoded.get("status", "active"),
            cooldown_until=cooldown_until,
            last_used=last_used,
        )

    async def mark_cooling(self, username: str) -> None:
        """Mark a Twitter account as cooling down after a rate limit.

        Cooldown is a flat ``cooldown_minutes`` (15 minutes by default,
        configurable via TWITTER_COOLDOWN_MINUTES env var).

        Args:
            username: The account to put in cooldown.
        """
        minutes = int(os.environ.get("TWITTER_COOLDOWN_MINUTES", str(self.cooldown_minutes)))
        cooldown_until = datetime.now(tz=timezone.utc) + timedelta(minutes=minutes)

        key = f"{_KEY_PREFIX}:{username}"
        await self._redis.hset(key, mapping={
            "status": "cooling_down",
            "cooldown_until": cooldown_until.isoformat(),
        })
        self.logger.warning(
            "Twitter account %s cooling for %d minutes (until %s)",
            username, minutes, cooldown_until.isoformat(),
        )

    async def release(self, username: str) -> None:
        """Update last_used timestamp after a successful request.

        Args:
            username: The account that was used.
        """
        key = f"{_KEY_PREFIX}:{username}"
        await self._redis.hset(key, "last_used", datetime.now(tz=timezone.utc).isoformat())

        # Auto-clear expired cooldown
        record = await self._get_account(username)
        if record and record.is_available and record.status == "cooling_down":
            await self._redis.hset(key, mapping={"status": "active", "cooldown_until": ""})

    # ------------------------------------------------------------------
    # Admin / observability
    # ------------------------------------------------------------------

    async def get_pool_status(self) -> list[dict[str, object]]:
        """Return a snapshot of all Twitter account statuses.

        Used by the GET /internal/twitter-pool/status admin endpoint.

        Returns:
            List of account status dicts (no passwords or cookies exposed).
        """
        statuses = []
        for i in range(1, 3):
            username = os.environ.get(f"TWITTER_ACCOUNT_{i}_USERNAME")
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
                    "last_used": (
                        record.last_used.isoformat() if record.last_used else None
                    ),
                })
        return statuses
