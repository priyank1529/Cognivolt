"""
tests/test_pipeline/test_extractors_base.py — BaseExtractor Tests
===================================================================
Tests shared utilities in BaseExtractor and BaseVideoExtractor:
sanitise_text, get_domain, truncate_text, and metadata_only builder.
"""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.workers.pipeline.extractors.base import BaseExtractor, BaseVideoExtractor
from app.workers.pipeline.schemas import CanonicalDocument


# ---------------------------------------------------------------------------
# Concrete test implementations (BaseExtractor is abstract)
# ---------------------------------------------------------------------------

class ConcreteExtractor(BaseExtractor):
    """Minimal concrete extractor for testing shared utilities."""

    async def extract(self, url: str) -> CanonicalDocument:
        return self._build_canonical(
            source_type="web_article",
            extraction_quality="full",
            raw_text="content",
            url=url,
        )


class ConcreteVideoExtractor(BaseVideoExtractor):
    """Minimal concrete video extractor for testing shared video utilities."""

    async def extract(self, url: str) -> CanonicalDocument:
        return self._build_canonical(
            source_type="youtube",
            extraction_quality="full",
            url=url,
        )


@pytest.fixture()
def extractor() -> ConcreteExtractor:
    return ConcreteExtractor(
        content_item_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
    )


@pytest.fixture()
def video_extractor() -> ConcreteVideoExtractor:
    return ConcreteVideoExtractor(
        content_item_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
    )


# ---------------------------------------------------------------------------
# _sanitize_text
# ---------------------------------------------------------------------------

class TestSanitizeText:
    def test_removes_null_bytes(self, extractor: ConcreteExtractor) -> None:
        result = extractor._sanitize_text("hello\x00world")
        assert "\x00" not in result

    def test_collapses_multiple_blank_lines(self, extractor: ConcreteExtractor) -> None:
        result = extractor._sanitize_text("line1\n\n\n\nline2")
        assert "\n\n\n" not in result

    def test_collapses_inline_spaces(self, extractor: ConcreteExtractor) -> None:
        result = extractor._sanitize_text("word    word")
        assert "    " not in result

    def test_empty_string_returns_empty(self, extractor: ConcreteExtractor) -> None:
        assert extractor._sanitize_text("") == ""

    def test_preserves_single_newlines(self, extractor: ConcreteExtractor) -> None:
        result = extractor._sanitize_text("line1\nline2")
        assert "line1\nline2" in result


# ---------------------------------------------------------------------------
# _get_domain
# ---------------------------------------------------------------------------

class TestGetDomain:
    def test_strips_www(self, extractor: ConcreteExtractor) -> None:
        assert extractor._get_domain("https://www.medium.com/article") == "medium.com"

    def test_returns_domain_only(self, extractor: ConcreteExtractor) -> None:
        assert extractor._get_domain("https://techcrunch.com/2024/article") == "techcrunch.com"

    def test_malformed_returns_original(self, extractor: ConcreteExtractor) -> None:
        result = extractor._get_domain("not-a-url")
        assert result  # Should not crash


# ---------------------------------------------------------------------------
# _truncate_text
# ---------------------------------------------------------------------------

class TestTruncateText:
    def test_short_text_unchanged(self, extractor: ConcreteExtractor) -> None:
        text = "short"
        assert extractor._truncate_text(text, max_chars=100) == text

    def test_long_text_truncated(self, extractor: ConcreteExtractor) -> None:
        text = "a" * 200
        result = extractor._truncate_text(text, max_chars=100)
        assert result.endswith("[TRUNCATED]")
        assert len(result) == 100 + len("\n\n[TRUNCATED]")

    def test_exactly_at_limit_unchanged(self, extractor: ConcreteExtractor) -> None:
        text = "x" * 50
        assert extractor._truncate_text(text, max_chars=50) == text


# ---------------------------------------------------------------------------
# _build_canonical
# ---------------------------------------------------------------------------

class TestBuildCanonical:
    def test_injects_content_item_id(self, extractor: ConcreteExtractor) -> None:
        doc = extractor._build_canonical(
            source_type="web_article",
            extraction_quality="full",
        )
        assert doc.content_item_id == extractor.content_item_id

    def test_injects_user_id(self, extractor: ConcreteExtractor) -> None:
        doc = extractor._build_canonical(
            source_type="web_article",
            extraction_quality="full",
        )
        assert doc.user_id == extractor.user_id

    def test_optional_fields_default(self, extractor: ConcreteExtractor) -> None:
        doc = extractor._build_canonical(
            source_type="web_article",
            extraction_quality="metadata_only",
        )
        assert doc.raw_text == ""
        assert doc.title == ""
        assert doc.author is None


# ---------------------------------------------------------------------------
# _run_with_timeout
# ---------------------------------------------------------------------------

class TestRunWithTimeout:
    @pytest.mark.asyncio
    async def test_completes_within_timeout(self, extractor: ConcreteExtractor) -> None:
        import asyncio

        async def fast_coro() -> str:
            return "result"

        result = await extractor._run_with_timeout(fast_coro(), 5.0)
        assert result == "result"

    @pytest.mark.asyncio
    async def test_raises_on_timeout(self, extractor: ConcreteExtractor) -> None:
        import asyncio

        from app.workers.pipeline.errors import ExtractionError

        async def slow_coro() -> None:
            await asyncio.sleep(10)

        with pytest.raises(ExtractionError, match="timed out"):
            await extractor._run_with_timeout(slow_coro(), 0.01)


# ---------------------------------------------------------------------------
# BaseVideoExtractor._cleanup_temp_files
# ---------------------------------------------------------------------------

class TestCleanupTempFiles:
    def test_cleanup_deletes_existing_file(
        self, tmp_path: "Path", video_extractor: ConcreteVideoExtractor
    ) -> None:
        from pathlib import Path

        f = tmp_path / "test.mp3"
        f.write_text("audio data")
        assert f.exists()

        video_extractor._cleanup_temp_files(f)
        assert not f.exists()

    def test_cleanup_ignores_missing_file(
        self, tmp_path: "Path", video_extractor: ConcreteVideoExtractor
    ) -> None:
        from pathlib import Path

        missing = tmp_path / "nonexistent.mp3"
        # Should not raise
        video_extractor._cleanup_temp_files(missing)

    def test_cleanup_ignores_none(
        self, video_extractor: ConcreteVideoExtractor
    ) -> None:
        # Should not raise
        video_extractor._cleanup_temp_files(None, None)


# ---------------------------------------------------------------------------
# _transcribe_audio — Groq-first, local-whisper fallback
# ---------------------------------------------------------------------------

class TestTranscribeAudioGroq:
    """Tests for Groq Whisper API integration in _transcribe_audio.

    The transcription path is:
      1. Groq Whisper API (if GROQ_API_KEY set) → fast, cloud
      2. local faster-whisper (always available fallback)
    """

    @pytest.mark.asyncio
    async def test_uses_groq_when_api_key_set(
        self, tmp_path: "Path", monkeypatch: "pytest.MonkeyPatch", video_extractor: ConcreteVideoExtractor
    ) -> None:
        """When GROQ_API_KEY is configured, Groq is called instead of local Whisper."""
        monkeypatch.setattr("app.config.settings.groq_api_key", "gsk_test_key")
        audio_file = tmp_path / "audio.mp3"
        audio_file.write_bytes(b"fake audio content")

        # _transcribe_with_groq is the new Groq entry point — mock it to verify routing
        with patch.object(video_extractor, "_transcribe_with_groq", return_value="groq result") as mock_groq:
            result = await video_extractor._transcribe_audio(audio_file)

        assert result == "groq result"
        mock_groq.assert_called_once_with(audio_file)

    @pytest.mark.asyncio
    async def test_falls_back_to_local_whisper_when_groq_raises(
        self, tmp_path: "Path", monkeypatch: "pytest.MonkeyPatch", video_extractor: ConcreteVideoExtractor
    ) -> None:
        """When Groq raises an exception, local faster-whisper is used instead."""
        monkeypatch.setattr("app.config.settings.groq_api_key", "gsk_test_key")
        audio_file = tmp_path / "audio.mp3"
        audio_file.write_bytes(b"fake audio")

        # Simulate Groq path failing → fallback to local
        with patch.object(video_extractor, "_transcribe_with_groq", side_effect=Exception("API error")):
            with patch.object(video_extractor, "_run_whisper_sync", return_value="local whisper result") as mock_local:
                result = await video_extractor._transcribe_audio(audio_file)

        assert result == "local whisper result"
        mock_local.assert_called_once()

    @pytest.mark.asyncio
    async def test_uses_local_whisper_when_no_groq_key(
        self, tmp_path: "Path", monkeypatch: "pytest.MonkeyPatch", video_extractor: ConcreteVideoExtractor
    ) -> None:
        """When GROQ_API_KEY is empty, local faster-whisper is used directly."""
        monkeypatch.setattr("app.config.settings.groq_api_key", "")
        audio_file = tmp_path / "audio.mp3"
        audio_file.write_bytes(b"fake audio")

        with patch.object(video_extractor, "_run_whisper_sync", return_value="local whisper result") as mock_local:
            result = await video_extractor._transcribe_audio(audio_file)

        assert result == "local whisper result"
        mock_local.assert_called_once()


class TestGroqTranscribeChunked:
    """Tests for large-file chunking when Groq's 24MB limit is exceeded.

    These test the internal _transcribe_with_groq → _groq_transcribe_chunked routing.
    """

    @pytest.mark.asyncio
    async def test_transcribe_with_groq_calls_chunked_for_large_file(
        self, tmp_path: "Path", monkeypatch: "pytest.MonkeyPatch", video_extractor: ConcreteVideoExtractor
    ) -> None:
        """_transcribe_with_groq routes to _groq_transcribe_chunked when file > 24MB."""
        monkeypatch.setattr("app.config.settings.groq_api_key", "gsk_test_key")
        large_file = tmp_path / "large_audio.mp3"
        large_file.write_bytes(b"x" * (25 * 1024 * 1024))  # 25 MB > 24 MB limit

        # Call _transcribe_with_groq directly — method doesn't exist yet → RED fail
        with patch.object(video_extractor, "_groq_transcribe_chunked", return_value="chunked result") as mock_chunk:
            result = await video_extractor._transcribe_with_groq(large_file)

        assert result == "chunked result"
        mock_chunk.assert_called_once_with(large_file)
