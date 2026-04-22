"""
tests/test_pipeline/test_account_pool.py — Account Pool Unit Tests (T8)
========================================================================
Tests Instagram and Twitter account pool rotation, cooldown tracking,
and all-accounts-cooling-down scenario.
Uses a mock Redis client to avoid real Redis dependency.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.workers.pipeline.instagram_pool import (
    AccountRecord,
    InstagramAccountPool,
    RandomisedRateController,
)
from app.workers.pipeline.twitter_pool import TwitterAccountPool, TwitterAccountRecord


# ---------------------------------------------------------------------------
# AccountRecord helpers
# ---------------------------------------------------------------------------

class TestAccountRecord:
    def test_active_account_is_available(self) -> None:
        record = AccountRecord(username="u1", session_file="/f", status="active")
        assert record.is_available is True

    def test_cooling_down_account_not_available(self) -> None:
        future = datetime.now(tz=timezone.utc) + timedelta(hours=1)
        record = AccountRecord(
            username="u1",
            session_file="/f",
            status="cooling_down",
            cooldown_until=future,
        )
        assert record.is_available is False

    def test_expired_cooldown_is_available(self) -> None:
        past = datetime.now(tz=timezone.utc) - timedelta(minutes=1)
        record = AccountRecord(
            username="u1",
            session_file="/f",
            status="cooling_down",
            cooldown_until=past,
        )
        assert record.is_available is True

    def test_cooling_down_no_timestamp_not_available(self) -> None:
        record = AccountRecord(
            username="u1",
            session_file="/f",
            status="cooling_down",
            cooldown_until=None,
        )
        assert record.is_available is False


# ---------------------------------------------------------------------------
# InstagramAccountPool
# ---------------------------------------------------------------------------

class TestInstagramAccountPool:
    def _make_pool(self, accounts: dict[str, AccountRecord]) -> InstagramAccountPool:
        """Build a pool with a mocked Redis client that returns pre-set accounts."""
        import json

        redis_mock = AsyncMock()

        async def mock_hgetall(key: str) -> dict[bytes, bytes]:
            username = key.split(":")[-1]
            record = accounts.get(username)
            if not record:
                return {}
            data = {
                b"username": record.username.encode(),
                b"session_file": record.session_file.encode(),
                b"status": record.status.encode(),
                b"cooldown_until": (
                    record.cooldown_until.isoformat().encode()
                    if record.cooldown_until else b""
                ),
                b"requests_today": str(record.requests_today).encode(),
                b"last_used": b"",
            }
            return data

        redis_mock.hgetall = mock_hgetall
        redis_mock.hset = AsyncMock()
        redis_mock.hincrby = AsyncMock()

        pool = InstagramAccountPool(redis_mock)
        return pool

    @pytest.mark.asyncio
    async def test_get_next_available_returns_active_account(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("INSTAGRAM_ACCOUNT_1_USERNAME", "throwaway_1")

        active_record = AccountRecord("throwaway_1", "/session", status="active")
        pool = self._make_pool({"throwaway_1": active_record})

        account = await pool.get_next_available()
        assert account is not None
        assert account.username == "throwaway_1"

    @pytest.mark.asyncio
    async def test_get_next_available_skips_cooling_account(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("INSTAGRAM_ACCOUNT_1_USERNAME", "throwaway_1")
        monkeypatch.setenv("INSTAGRAM_ACCOUNT_2_USERNAME", "throwaway_2")

        cooling_record = AccountRecord(
            "throwaway_1",
            "/session_1",
            status="cooling_down",
            cooldown_until=datetime.now(tz=timezone.utc) + timedelta(hours=1),
        )
        active_record = AccountRecord("throwaway_2", "/session_2", status="active")
        pool = self._make_pool({"throwaway_1": cooling_record, "throwaway_2": active_record})

        account = await pool.get_next_available()
        assert account is not None
        assert account.username == "throwaway_2"

    @pytest.mark.asyncio
    async def test_get_next_available_returns_none_when_all_cooling(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("INSTAGRAM_ACCOUNT_1_USERNAME", "throwaway_1")

        cooling_record = AccountRecord(
            "throwaway_1",
            "/session",
            status="cooling_down",
            cooldown_until=datetime.now(tz=timezone.utc) + timedelta(hours=1),
        )
        pool = self._make_pool({"throwaway_1": cooling_record})

        account = await pool.get_next_available()
        assert account is None

    @pytest.mark.asyncio
    async def test_mark_cooling_calls_redis_hset(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("INSTAGRAM_ACCOUNT_1_USERNAME", "throwaway_1")

        active_record = AccountRecord("throwaway_1", "/session", status="active")
        pool = self._make_pool({"throwaway_1": active_record})

        await pool.mark_cooling("throwaway_1")
        # Verify Redis was called with cooling_down status
        pool._redis.hset.assert_called_once()  # type: ignore[attr-defined]
        call_kwargs = pool._redis.hset.call_args  # type: ignore[attr-defined]
        assert "cooling_down" in str(call_kwargs)


# ---------------------------------------------------------------------------
# RandomisedRateController
# ---------------------------------------------------------------------------

class TestRandomisedRateController:
    def test_sleep_uses_randomised_range(self) -> None:
        import time
        from unittest.mock import patch

        controller = RandomisedRateController(
            context=None, min_delay=15.0, max_delay=30.0
        )
        sleep_durations = []

        with patch.object(time, "sleep", side_effect=lambda s: sleep_durations.append(s)):
            for _ in range(10):
                controller.sleep(0)  # original secs param is ignored

        for d in sleep_durations:
            assert 15.0 <= d <= 30.0, f"Delay {d} outside [15, 30] range"

    def test_count_per_sliding_window_is_conservative(self) -> None:
        controller = RandomisedRateController(context=None)
        assert controller.count_per_sliding_window("any_type") == 5


# ---------------------------------------------------------------------------
# TwitterAccountRecord
# ---------------------------------------------------------------------------

class TestTwitterAccountRecord:
    def test_active_is_available(self) -> None:
        record = TwitterAccountRecord("tw1", "e@mail.com", status="active")
        assert record.is_available is True

    def test_cooling_not_available(self) -> None:
        future = datetime.now(tz=timezone.utc) + timedelta(hours=1)
        record = TwitterAccountRecord(
            "tw1", "e@mail.com", status="cooling_down", cooldown_until=future
        )
        assert record.is_available is False


# ---------------------------------------------------------------------------
# TwitterAccountPool
# ---------------------------------------------------------------------------

class TestTwitterAccountPool:
    @pytest.mark.asyncio
    async def test_mark_cooling_sets_status(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("TWITTER_ACCOUNT_1_USERNAME", "tw_user_1")
        monkeypatch.setenv("TWITTER_COOLDOWN_MINUTES", "15")

        redis_mock = AsyncMock()
        redis_mock.hset = AsyncMock()
        redis_mock.hgetall = AsyncMock(return_value={})

        pool = TwitterAccountPool(redis_mock)
        await pool.mark_cooling("tw_user_1")

        redis_mock.hset.assert_called_once()
        call_kwargs = redis_mock.hset.call_args
        assert "cooling_down" in str(call_kwargs)

    @pytest.mark.asyncio
    async def test_get_pool_status_empty_when_no_accounts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # No env vars set — empty pool
        monkeypatch.delenv("TWITTER_ACCOUNT_1_USERNAME", raising=False)
        monkeypatch.delenv("TWITTER_ACCOUNT_2_USERNAME", raising=False)

        redis_mock = AsyncMock()
        redis_mock.hgetall = AsyncMock(return_value={})

        pool = TwitterAccountPool(redis_mock)
        status = await pool.get_pool_status()
        assert status == []
