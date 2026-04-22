"""
tests/test_pipeline/test_youtube_extractor.py — YouTubeExtractor Tests
======================================================================
Tests timeout behavior on Tier 1 (15s) and Tier 2 (25s), Tier 0
(YouTube Data API v3), and parallel metadata + Tier 1 execution.
"""

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.workers.pipeline.extractors.youtube import YouTubeExtractor
from app.workers.pipeline.schemas import CanonicalDocument


@pytest.fixture()
def extractor() -> YouTubeExtractor:
    return YouTubeExtractor(
        content_item_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
    )


@pytest.fixture()
def sample_metadata() -> dict:
    return {
        "title": "Test Video",
        "description": "A test video description",
        "duration": 600,
        "uploader": "Test Channel",
    }


# ---------------------------------------------------------------------------
# Timeout behavior
# ---------------------------------------------------------------------------

class TestYouTubeExtractorTimeouts:
    """Tests that Tier 1 and Tier 2 are wrapped with timeouts, and that the
    fallback chain continues when a tier times out."""

    @pytest.mark.asyncio
    async def test_continues_to_tier2_when_tier1_times_out(
        self, extractor: YouTubeExtractor, sample_metadata: dict
    ) -> None:
        """When Tier 1 exceeds 15s, extraction continues to Tier 2."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        with patch.object(extractor, "_fetch_metadata", return_value=sample_metadata):
            with patch.object(extractor, "_tier1_transcript_api", side_effect=asyncio.TimeoutError):
                with patch.object(extractor, "_tier2_subtitle_file", return_value="tier2 transcript") as mock_t2:
                    with patch.object(extractor, "_tier3_whisper_asr", return_value=None) as mock_t3:
                        doc = await extractor.extract(url)

        assert doc.raw_text == "tier2 transcript"
        mock_t2.assert_called_once_with(url)
        mock_t3.assert_not_called()

    @pytest.mark.asyncio
    async def test_continues_to_tier3_when_tier2_times_out(
        self, extractor: YouTubeExtractor, sample_metadata: dict
    ) -> None:
        """When Tier 2 exceeds 25s, extraction continues to Tier 3 (Whisper)."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        with patch.object(extractor, "_fetch_metadata", return_value=sample_metadata):
            with patch.object(extractor, "_tier1_transcript_api", return_value=None):
                with patch.object(extractor, "_tier2_subtitle_file", side_effect=asyncio.TimeoutError):
                    with patch.object(extractor, "_tier3_whisper_asr", return_value="tier3 transcript") as mock_t3:
                        doc = await extractor.extract(url)

        assert doc.raw_text == "tier3 transcript"
        mock_t3.assert_called_once_with(url)

    @pytest.mark.asyncio
    async def test_all_tiers_fail_returns_metadata_only(
        self, extractor: YouTubeExtractor, sample_metadata: dict
    ) -> None:
        """When all tiers fail or time out, metadata_only is returned."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        with patch.object(extractor, "_fetch_metadata", return_value=sample_metadata):
            with patch.object(extractor, "_tier1_transcript_api", return_value=None):
                with patch.object(extractor, "_tier2_subtitle_file", return_value=None):
                    with patch.object(extractor, "_tier3_whisper_asr", return_value=None):
                        doc = await extractor.extract(url)

        assert doc.extraction_quality == "metadata_only"
        assert doc.raw_text == ""

    @pytest.mark.asyncio
    async def test_tier1_times_out_fast(
        self, extractor: YouTubeExtractor, sample_metadata: dict
    ) -> None:
        """Tier 1 is enforced with a 15s timeout — slow Tier 1 returns None."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        with patch.object(extractor, "_fetch_metadata", return_value=sample_metadata):
            with patch.object(extractor, "_tier1_transcript_api", side_effect=asyncio.TimeoutError):
                with patch.object(extractor, "_tier2_subtitle_file", return_value=None):
                    with patch.object(extractor, "_tier3_whisper_asr", return_value=None):
                        doc = await extractor.extract(url)

        assert doc.extraction_quality == "metadata_only"

    @pytest.mark.asyncio
    async def test_tier2_times_out_fast(
        self, extractor: YouTubeExtractor, sample_metadata: dict
    ) -> None:
        """Tier 2 is enforced with a 25s timeout — slow Tier 2 returns None."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        with patch.object(extractor, "_fetch_metadata", return_value=sample_metadata):
            with patch.object(extractor, "_tier1_transcript_api", return_value=None):
                with patch.object(extractor, "_tier2_subtitle_file", side_effect=asyncio.TimeoutError):
                    with patch.object(extractor, "_tier3_whisper_asr", return_value=None):
                        doc = await extractor.extract(url)

        assert doc.extraction_quality == "metadata_only"


# ---------------------------------------------------------------------------
# Tier 0 — YouTube Data API v3
# ---------------------------------------------------------------------------

class TestTier0YouTubeDataAPI:
    """Tests for Tier 0: YouTube Data API v3 with timedtext fallback.

    Tier 0 is the fastest path — no download required. It uses the official
    YouTube Data API for metadata and the timedtext endpoint for captions.
    """

    @pytest.mark.asyncio
    async def test_tier0_returns_none_when_no_api_key(
        self, extractor: YouTubeExtractor
    ) -> None:
        """When youtube_api_key is empty, Tier 0 is skipped."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        with patch("app.config.settings.youtube_api_key", ""):
            doc = await extractor._tier0_youtube_api("dQw4w9WgXcQ", url)

        assert doc is None

    @pytest.mark.asyncio
    async def test_tier0_returns_transcript_when_available(
        self, extractor: YouTubeExtractor
    ) -> None:
        """When YouTube Data API returns snippet and timedtext is available,
        returns a CanonicalDocument with extraction_quality='full'."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        mock_api_response = MagicMock()
        mock_api_response.status_code = 200
        mock_api_response.json.return_value = {
            "items": [{
                "snippet": {
                    "title": "Test Video",
                    "description": "Description",
                    "channelTitle": "Channel",
                }
            }]
        }

        mock_async_client = AsyncMock()
        mock_async_client.__aenter__.return_value.get.return_value = mock_api_response

        with patch.object(extractor, "_fetch_timedtext", new_callable=AsyncMock, return_value="Hello world transcript"):
            with patch("httpx.AsyncClient", return_value=mock_async_client):
                with patch("app.config.settings.youtube_api_key", "fake_api_key"):
                    doc = await extractor._tier0_youtube_api("dQw4w9WgXcQ", url)

        assert doc is not None
        assert doc.extraction_quality == "full"
        assert "Hello world transcript" in doc.raw_text

    @pytest.mark.asyncio
    async def test_tier0_returns_none_when_timedtext_unavailable(
        self, extractor: YouTubeExtractor
    ) -> None:
        """When timedtext endpoint returns 404, Tier 0 returns None (falls
        through to Tier 1)."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        mock_api_response = MagicMock()
        mock_api_response.status_code = 200
        mock_api_response.json.return_value = {
            "items": [{
                "snippet": {
                    "title": "Test Video",
                    "description": "Description",
                    "channelTitle": "Channel",
                }
            }]
        }

        mock_async_client = AsyncMock()
        mock_async_client.__aenter__.return_value.get.return_value = mock_api_response

        with patch.object(extractor, "_fetch_timedtext", new_callable=AsyncMock, return_value=None):
            with patch("httpx.AsyncClient", return_value=mock_async_client):
                with patch("app.config.settings.youtube_api_key", "fake_api_key"):
                    doc = await extractor._tier0_youtube_api("dQw4w9WgXcQ", url)

        assert doc is None

    @pytest.mark.asyncio
    async def test_tier0_is_called_first_in_extract(
        self, extractor: YouTubeExtractor, sample_metadata: dict
    ) -> None:
        """When Tier 0 succeeds, Tiers 1/2/3 are not called."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        with patch.object(extractor, "_fetch_metadata", return_value=sample_metadata):
            with patch.object(extractor, "_tier0_youtube_api", return_value=CanonicalDocument(
                id=uuid.uuid4(),
                content_item_id=uuid.uuid4(),
                user_id=uuid.uuid4(),
                source_type="youtube",
                extraction_quality="full",
                raw_text="tier0 transcript",
                url=url,
            )) as mock_t0:
                with patch.object(extractor, "_tier1_transcript_api", return_value=None) as mock_t1:
                    with patch.object(extractor, "_tier2_subtitle_file", return_value=None) as mock_t2:
                        with patch.object(extractor, "_tier3_whisper_asr", return_value=None) as mock_t3:
                            doc = await extractor.extract(url)

        mock_t0.assert_called_once()
        mock_t1.assert_not_called()
        mock_t2.assert_not_called()
        mock_t3.assert_not_called()
        assert doc.raw_text == "tier0 transcript"

    def test_parse_iso8601_duration(
        self, extractor: YouTubeExtractor
    ) -> None:
        """ISO 8601 duration PT1H2M3S parses to 3723 seconds."""
        assert extractor._parse_iso8601_duration("PT1H2M3S") == 3723
        assert extractor._parse_iso8601_duration("PT2H30M") == 9000
        assert extractor._parse_iso8601_duration("PT45S") == 45
        assert extractor._parse_iso8601_duration("PT1H") == 3600


# ---------------------------------------------------------------------------
# Parallel execution — metadata + Tier 1
# ---------------------------------------------------------------------------

class TestParallelMetadataAndTier1:
    """Tests that metadata and Tier 1 transcript fetch run concurrently."""

    @pytest.mark.asyncio
    async def test_metadata_and_tier1_run_concurrently(
        self, extractor: YouTubeExtractor, sample_metadata: dict
    ) -> None:
        """Metadata fetch and Tier 1 run concurrently, not sequentially.

        This is verified by patching Tier 1 to sleep briefly and checking
        that the total elapsed time is close to max(metadata_time, tier1_time),
        not metadata_time + tier1_time.
        """
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        import time

        async def slow_metadata():
            await asyncio.sleep(0.5)
            return sample_metadata

        async def slow_tier1():
            await asyncio.sleep(0.3)
            return None  # Tier 1 unavailable, falls through

        start = time.monotonic()

        with patch.object(extractor, "_fetch_metadata", new_callable=AsyncMock, side_effect=slow_metadata):
            with patch.object(extractor, "_tier1_transcript_api", new_callable=AsyncMock, side_effect=slow_tier1):
                with patch.object(extractor, "_tier2_subtitle_file", return_value="tier2 transcript"):
                    with patch.object(extractor, "_tier3_whisper_asr", return_value=None):
                        doc = await extractor.extract(url)

        elapsed = time.monotonic() - start

        # If sequential: 0.5 + 0.3 = 0.8s minimum
        # If parallel: max(0.5, 0.3) ≈ 0.5s (plus overhead)
        # Allow 0.7s as the cutoff — anything above means sequential
        assert elapsed < 0.7, f"Expected parallel execution (<0.7s), got {elapsed:.2f}s — likely sequential"
        assert doc.raw_text == "tier2 transcript"
