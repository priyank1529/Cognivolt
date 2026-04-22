"""
extractors/base.py — Abstract Base Classes for all Extractors
=============================================================
Defines the OOP hierarchy that all concrete extractors inherit from.
No code duplication: shared utilities live here once and are reused
via inheritance.

Hierarchy:
    BaseExtractor  (abstract, all extractors)
    ├── BaseVideoExtractor  (abstract, YouTube + TikTok + video files)
    │   Adds: _transcribe_audio(), _extract_audio(), _cleanup_temp_files()
    ├── BaseSocialMediaExtractor  (abstract, Instagram + Twitter)
    │   Adds: account pool wiring, 429 rotation logic
    │   └── BaseInstagramExtractor  (abstract, Instagram reel + profile)
    │       Adds: Instaloader session management, shortcode parsing
    └── BaseFileExtractor  (abstract, all file upload types)
        Adds: file size check, temp path management

Every concrete extractor must implement the single abstract method:
    async def extract(self, url: str) -> CanonicalDocument

Usage:
    class WebExtractor(BaseExtractor):
        async def extract(self, url: str) -> CanonicalDocument:
            ...

    # For video:
    class YouTubeExtractor(BaseVideoExtractor):
        async def extract(self, url: str) -> CanonicalDocument:
            ...
"""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

import httpx

from app.workers.pipeline.errors import ExtractionError, RateLimitError
from app.workers.pipeline.schemas import CanonicalDocument, ExtractionQuality, SourceType

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# BaseExtractor — root ABC shared by every extractor
# ---------------------------------------------------------------------------

class BaseExtractor(ABC):
    """Root abstract extractor.

    Provides utilities used by every concrete extractor:
      - Canonical document builder (_build_canonical)
      - Metadata-only fallback  (_build_metadata_only)
      - Open Graph scraper      (_fetch_open_graph)
      - Async timeout wrapper   (_run_with_timeout)
      - Text sanitiser          (_sanitize_text)
      - Domain helper           (_get_domain)

    Every subclass must implement:
        async def extract(self, url: str) -> CanonicalDocument
    """

    # Default HTTP request timeout in seconds — can be overridden per class.
    _http_timeout: float = 15.0

    # User-Agent string used for all outbound HTTP requests.
    _user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )

    def __init__(self, content_item_id: uuid.UUID, user_id: uuid.UUID) -> None:
        """Initialise with the IDs required for every CanonicalDocument.

        Args:
            content_item_id: FK to content_items table.
            user_id:         Owner of this content item (user-scoping rule).
        """
        self.content_item_id = content_item_id
        self.user_id = user_id
        self.logger = logging.getLogger(
            f"{__name__}.{self.__class__.__name__}"
        )

    # ------------------------------------------------------------------
    # Abstract interface — every subclass must implement this
    # ------------------------------------------------------------------

    @abstractmethod
    async def extract(self, url: str) -> CanonicalDocument:
        """Extract content from ``url`` and return a CanonicalDocument.

        Implementations must:
          1. Attempt the primary extraction strategy.
          2. Fall back through the degradation chain on failure.
          3. Always return a CanonicalDocument — never raise unhandled exceptions.
             (Raise only the typed errors from pipeline/errors.py; those are
              caught and handled by the Celery orchestrator.)

        Args:
            url: The source URL to extract content from.

        Returns:
            A fully populated CanonicalDocument.
        """
        ...

    # ------------------------------------------------------------------
    # Canonical document builder
    # ------------------------------------------------------------------

    def _build_canonical(
        self,
        source_type: SourceType,
        extraction_quality: ExtractionQuality,
        raw_text: str = "",
        title: str = "",
        author: str | None = None,
        url: str | None = None,
        **kwargs: object,
    ) -> CanonicalDocument:
        """Build a CanonicalDocument from keyword arguments.

        Injects ``content_item_id`` and ``user_id`` automatically so
        individual extractors do not need to pass them on every call.

        Args:
            source_type:        Which extractor produced this (e.g. "youtube").
            extraction_quality: Accuracy level ("full", "partial", "metadata_only").
            raw_text:           The extracted body text.
            title:              Document title.
            author:             Author / channel / username.
            url:                Source URL.
            **kwargs:           Any other CanonicalDocument fields.

        Returns:
            A validated CanonicalDocument instance.
        """
        return CanonicalDocument(
            source_type=source_type,
            extraction_quality=extraction_quality,
            raw_text=raw_text,
            title=title,
            author=author,
            url=url,
            content_item_id=self.content_item_id,
            user_id=self.user_id,
            **kwargs,  # type: ignore[arg-type]
        )

    # ------------------------------------------------------------------
    # Metadata-only fallback
    # ------------------------------------------------------------------

    async def _build_metadata_only(
        self,
        url: str,
        source_type: SourceType,
        title: str = "",
        description: str = "",
        author: str | None = None,
    ) -> CanonicalDocument:
        """Return a metadata_only document when full extraction is impossible.

        If ``title`` or ``description`` are empty the method attempts to fetch
        them from Open Graph meta tags before falling back to the domain name.

        Args:
            url:         The original source URL.
            source_type: The classified source type for this URL.
            title:       Known title (skip OG fetch if provided).
            description: Known description (skip OG fetch if provided).
            author:      Author if known.

        Returns:
            A CanonicalDocument with extraction_quality="metadata_only".
        """
        if not title or not description:
            self.logger.debug("Fetching Open Graph metadata as fallback: %s", url)
            og = await self._fetch_open_graph(url)
            title = title or og.get("title", "")
            description = description or og.get("description", "")
            author = author or og.get("author")

        # Last resort: use the domain as the title
        if not title:
            title = self._get_domain(url)

        return self._build_canonical(
            source_type=source_type,
            extraction_quality="metadata_only",
            raw_text="",
            title=title,
            author=author,
            url=url,
            # AI pipeline can use description as a seed if raw_text is empty
            entity_hints=[description] if description else [],
        )

    # ------------------------------------------------------------------
    # Open Graph metadata scraper
    # ------------------------------------------------------------------

    async def _fetch_open_graph(self, url: str) -> dict[str, str]:
        """Fetch og:title, og:description, and meta author from a URL.

        Used as the last-resort metadata source when full extraction fails.
        Returns an empty dict on any error — never raises.

        Args:
            url: The page to scrape meta tags from.

        Returns:
            Dict with keys: "title", "description", "author".
        """
        result: dict[str, str] = {}
        try:
            headers = {"User-Agent": self._user_agent}
            async with httpx.AsyncClient(
                timeout=self._http_timeout,
                follow_redirects=True,
            ) as client:
                response = await client.get(url, headers=headers)
                response.raise_for_status()
                html = response.text

            # Parse og:title
            og_title = re.search(
                r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
                html, re.IGNORECASE
            )
            if og_title:
                result["title"] = og_title.group(1).strip()

            # Fallback: <title> tag
            if "title" not in result:
                title_tag = re.search(r"<title[^>]*>([^<]+)</title>", html, re.IGNORECASE)
                if title_tag:
                    result["title"] = title_tag.group(1).strip()

            # og:description
            og_desc = re.search(
                r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
                html, re.IGNORECASE
            )
            if og_desc:
                result["description"] = og_desc.group(1).strip()

            # meta author
            meta_author = re.search(
                r'<meta[^>]+name=["\']author["\'][^>]+content=["\']([^"\']+)["\']',
                html, re.IGNORECASE
            )
            if meta_author:
                result["author"] = meta_author.group(1).strip()

        except Exception as exc:
            self.logger.debug("Open Graph fetch failed for %s: %s", url, exc)

        return result

    # ------------------------------------------------------------------
    # Timeout wrapper
    # ------------------------------------------------------------------

    async def _run_with_timeout(
        self,
        coro: "asyncio.Future[object]",
        timeout_seconds: float,
        description: str = "operation",
    ) -> object:
        """Run ``coro`` with a hard timeout.

        Wraps ``asyncio.wait_for`` with a friendly ExtractionError on timeout.

        Args:
            coro:            The coroutine or future to execute.
            timeout_seconds: Maximum time in seconds before abort.
            description:     Human-readable name used in the error message.

        Returns:
            The result of the coroutine.

        Raises:
            ExtractionError: If the coroutine does not complete within the timeout.
        """
        try:
            return await asyncio.wait_for(coro, timeout=timeout_seconds)  # type: ignore[arg-type]
        except asyncio.TimeoutError:
            raise ExtractionError(
                f"{description} timed out after {timeout_seconds}s",
                url=getattr(self, "_current_url", None),
            )

    # ------------------------------------------------------------------
    # Text utilities
    # ------------------------------------------------------------------

    def _sanitize_text(self, text: str) -> str:
        """Remove null bytes, control characters, and excessive whitespace.

        Applied by the normaliser, but individual extractors can call this
        on raw library output to prevent downstream schema errors.

        Args:
            text: Raw text from an extractor or library.

        Returns:
            Cleaned text safe for storage and LLM consumption.
        """
        if not text:
            return ""

        # Remove null bytes and most control characters (keep newlines + tabs)
        text = "".join(
            ch for ch in text
            if ch == "\n" or ch == "\t" or not unicodedata.category(ch).startswith("C")
        )

        # Collapse runs of blank lines to at most two consecutive newlines
        text = re.sub(r"\n{3,}", "\n\n", text)

        # Collapse runs of spaces/tabs on a single line
        text = re.sub(r"[ \t]{2,}", " ", text)

        return text.strip()

    def _get_domain(self, url: str) -> str:
        """Extract the bare domain name from a URL (e.g. 'medium.com').

        Used as a title fallback when no title can be detected.

        Args:
            url: Any valid URL string.

        Returns:
            Domain without 'www.' prefix, or the original URL on parse failure.
        """
        try:
            parsed = urlparse(url)
            return parsed.netloc.lstrip("www.") or url
        except Exception:
            return url

    def _truncate_text(self, text: str, max_chars: int = 50_000) -> str:
        """Truncate ``text`` to ``max_chars`` and append a [TRUNCATED] marker.

        Args:
            text:      The text to potentially truncate.
            max_chars: Hard character limit (default 50,000).

        Returns:
            Original text if within limit, otherwise truncated with marker.
        """
        if len(text) <= max_chars:
            return text
        return text[:max_chars] + "\n\n[TRUNCATED]"


# ---------------------------------------------------------------------------
# BaseVideoExtractor — shared audio/video processing
# ---------------------------------------------------------------------------

class BaseVideoExtractor(BaseExtractor, ABC):
    """Abstract base for extractors that process audio or video content.

    Inheriting classes:
        YouTubeExtractor    — 3-tier transcript fallback
        TikTokVideoExtractor — caption + Whisper fallback
        FileExtractor       — for mp4/mov/webm file uploads

    Shared capabilities:
        _transcribe_audio(audio_path)   — faster-whisper ASR
        _extract_audio(video_path)      — ffmpeg strip to audio-only
        _cleanup_temp_files(*paths)     — always delete temp files
    """

    # Whisper model size — overridden from settings at runtime.
    _whisper_model_size: str = "small"
    _whisper_device: str = "cpu"

    # Groq Whisper API: free tier, fast cloud transcription.
    # https://console.groq.com/docs/whisper
    GROQ_SIZE_LIMIT = 24 * 1024 * 1024  # 24 MB — Groq file size cap

    async def _transcribe_audio(self, audio_path: Path) -> str:
        """Transcribe an audio file using Groq Whisper API or local faster-whisper.

        Routing:
          1. GROQ_API_KEY set → Groq Whisper API (fast, cloud)
          2. Groq fails → local faster-whisper fallback
          3. No GROQ_API_KEY → local faster-whisper directly

        Args:
            audio_path: Path to the audio file to transcribe.

        Returns:
            Transcribed text with segments joined by spaces.

        Raises:
            ExtractionError: If all transcription paths fail.
        """
        from app.config import settings

        if settings.groq_api_key:
            try:
                return await self._transcribe_with_groq(audio_path)
            except Exception as exc:
                self.logger.warning(
                    "Groq transcription failed for %s (%s); falling back to local Whisper",
                    audio_path,
                    exc,
                )
                # Fall through to local whisper

        # Local faster-whisper fallback
        return await self._run_whisper_async(str(audio_path))

    async def _transcribe_with_groq(self, audio_path: Path) -> str:
        """Transcribe via Groq Whisper API, with chunking for files > 24 MB.

        Args:
            audio_path: Path to the audio file.

        Returns:
            Transcribed text.

        Raises:
            Exception: Propagates from Groq API on failure.
        """
        size = audio_path.stat().st_size
        if size > self.GROQ_SIZE_LIMIT:
            return await self._groq_transcribe_chunked(audio_path)
        return await self._run_groq_sync(audio_path)

    async def _run_groq_sync(self, audio_path: Path) -> str:
        """Synchronous Groq Whisper API call — runs in thread pool.

        Args:
            audio_path: Path to the audio file.

        Returns:
            Transcribed text.
        """
        from groq import Groq

        client = Groq(api_key=settings.groq_api_key)
        self.logger.info("Transcribing audio with Groq Whisper: %s", audio_path)

        def _call() -> str:
            with open(audio_path, "rb") as f:
                response = client.audio.transcriptions.create(
                    file=f,
                    model="whisper-large-v3",
                    response_format="text",
                )
            return response.text  # type: ignore[return-value]

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _call)

    async def _groq_transcribe_chunked(self, audio_path: Path) -> str:
        """Transcribe large audio via Groq by chunking with ffmpeg.

        Uses ffmpeg to split the file into 20-minute segments, transcribes
        each via Groq, then joins the results.

        Args:
            audio_path: Path to the audio file (> 24 MB).

        Returns:
            Transcribed text from all chunks joined by spaces.
        """
        import re
        import subprocess

        self.logger.info("Chunking audio for Groq transcription: %s", audio_path)

        # Chunk into 20-minute (1200 s) segments to stay well under Groq limits
        segment_duration = 1200
        output_template = str(audio_path.with_suffix("")) + "_chunk_%02d.m4a"

        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y",
            "-i", str(audio_path),
            "-f", "segment",
            "-segment_time", str(segment_duration),
            "-c:a", "aac",
            output_template,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()

        # Collect chunk files (ffmpeg creates chunk_01.m4a, chunk_02.m4a, ...)
        audio_dir = audio_path.parent
        chunk_files = sorted(audio_dir.glob("chunk_*.m4a"))

        try:
            transcripts: list[str] = []
            for chunk_path in chunk_files:
                transcript = await self._run_groq_sync(chunk_path)
                transcripts.append(transcript)
            return " ".join(transcripts)
        finally:
            # Always clean up chunk files
            for chunk_path in chunk_files:
                chunk_path.unlink(missing_ok=True)

    async def _run_whisper_async(self, audio_path: str) -> str:
        """Run local faster-whisper in a thread pool — doesn't block the event loop.

        Args:
            audio_path: Path string to the audio file.

        Returns:
            All segment texts joined by a single space.

        Raises:
            ExtractionError: If faster-whisper fails or the file is unreadable.
        """
        try:
            self.logger.info("Transcribing audio with local Whisper: %s", audio_path)
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, self._run_whisper_sync, audio_path)
        except ImportError:
            raise ExtractionError(
                "faster-whisper is not installed. "
                "Run: pip install faster-whisper"
            )
        except Exception as exc:
            raise ExtractionError(
                f"Whisper transcription failed for {audio_path}: {exc}"
            ) from exc

    def _run_whisper_sync(self, audio_path: str) -> str:
        """Synchronous Whisper transcription — called from executor.

        Separated so it can be patched in tests without needing asyncio.

        Args:
            audio_path: Path string to the audio file.

        Returns:
            All segment texts joined by a single space.
        """
        from faster_whisper import WhisperModel  # noqa: PLC0415

        model = WhisperModel(
            self._whisper_model_size,
            device=self._whisper_device,
            compute_type="int8",
        )
        segments, _ = model.transcribe(audio_path, beam_size=5)
        return " ".join(seg.text.strip() for seg in segments)

    async def _extract_audio(self, video_path: Path, output_path: Path) -> Path:
        """Extract audio track from a video file using ffmpeg.

        Produces an m4a/mp3 audio-only file. The caller is responsible for
        deleting both the video and the audio file afterwards.

        Args:
            video_path:  Path to the input video file.
            output_path: Desired path for the output audio file.

        Returns:
            ``output_path`` after successful extraction.

        Raises:
            ExtractionError: If ffmpeg fails or is not installed.
        """
        import subprocess  # noqa: PLC0415 — stdlib, not heavy

        cmd = [
            "ffmpeg", "-y",             # overwrite output without prompting
            "-i", str(video_path),      # input video
            "-vn",                       # strip video stream
            "-acodec", "copy",           # copy audio stream (no re-encode)
            str(output_path),
        ]
        self.logger.debug("Running ffmpeg: %s", " ".join(cmd))

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()

        if proc.returncode != 0:
            raise ExtractionError(
                f"ffmpeg failed (exit {proc.returncode}): {stderr.decode()[:300]}"
            )
        return output_path

    def _cleanup_temp_files(self, *paths: Path | None) -> None:
        """Delete temporary files — always called in a try/finally block.

        Silently ignores missing files. Logs warnings if deletion fails.

        Args:
            *paths: Zero or more file paths to delete (None values are ignored).
        """
        for path in paths:
            if path is None:
                continue
            try:
                path.unlink(missing_ok=True)
                self.logger.debug("Deleted temp file: %s", path)
            except OSError as exc:
                self.logger.warning("Failed to delete temp file %s: %s", path, exc)


# ---------------------------------------------------------------------------
# BaseSocialMediaExtractor — account pool + 429 rotation
# ---------------------------------------------------------------------------

class BaseSocialMediaExtractor(BaseExtractor, ABC):
    """Abstract base for extractors that require authenticated throwaway accounts.

    Inheriting classes:
        BaseInstagramExtractor  → InstagramReelExtractor, InstagramProfileExtractor
        TwitterExtractor

    Shared capabilities:
        _handle_rate_limit(username, platform) — mark cooling + raise RateLimitError
    """

    # Subclasses set the platform name for RateLimitError context.
    _platform: str = "unknown"

    def _handle_rate_limit(self, username: str | None = None) -> None:
        """Raise a RateLimitError with the platform and account context.

        Called when the platform returns HTTP 429 or equivalent. The Celery
        orchestrator catches RateLimitError and:
          1. Calls account_pool.mark_cooling(username).
          2. Re-enqueues the job with a platform-specific delay.

        Args:
            username: The account that was rate-limited (for pool rotation).

        Raises:
            RateLimitError: Always — this method never returns normally.
        """
        self.logger.warning(
            "Rate limit hit on platform=%s account=%s", self._platform, username
        )
        raise RateLimitError(
            f"Rate limited by {self._platform}",
            platform=self._platform,
            username=username,
        )


# ---------------------------------------------------------------------------
# BaseInstagramExtractor — Instaloader session + shortcode parsing
# ---------------------------------------------------------------------------

class BaseInstagramExtractor(BaseSocialMediaExtractor, ABC):
    """Abstract base for both Instagram extractors (reel + profile).

    Provides:
        _get_instaloader(account)  — load session file into Instaloader instance
        _parse_shortcode(url)      — extract reel shortcode from URL
        _parse_username(url)       — extract profile username from URL

    Both InstagramReelExtractor and InstagramProfileExtractor inherit this.
    """

    _platform = "instagram"

    def _parse_shortcode(self, url: str) -> str:
        """Extract the shortcode from an Instagram reel or post URL.

        Patterns handled:
          instagram.com/reel/{shortcode}/
          instagram.com/p/{shortcode}/

        Args:
            url: Full Instagram reel or post URL.

        Returns:
            The shortcode string (e.g. "Cx3kLmN1234").

        Raises:
            ExtractionError: If the URL does not match the expected pattern.
        """
        match = re.search(r"/(?:reel|p)/([A-Za-z0-9_-]+)/?", url)
        if not match:
            raise ExtractionError(
                f"Could not parse Instagram shortcode from URL: {url}", url=url
            )
        return match.group(1)

    def _parse_instagram_username(self, url: str) -> str:
        """Extract the username from an Instagram profile URL.

        Pattern: instagram.com/{username}/

        Args:
            url: Full Instagram profile URL.

        Returns:
            The username string (e.g. "natgeo").

        Raises:
            ExtractionError: If the username cannot be parsed.
        """
        parsed = urlparse(url)
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if not parts:
            raise ExtractionError(
                f"Could not parse Instagram username from URL: {url}", url=url
            )
        # Filter known non-profile path segments
        non_profile = {"reel", "p", "stories", "tv", "explore", "accounts"}
        if parts[0].lower() in non_profile:
            raise ExtractionError(
                f"URL is not a profile page: {url}", url=url
            )
        return parts[0]

    def _get_instaloader(self, session_file: str) -> "object":
        """Load an Instaloader instance from a saved session file.

        The session file is created once via the ops/account-setup.md procedure
        and stored in /secrets/. It is never committed to version control.

        Args:
            session_file: Absolute path to the Instaloader session file.

        Returns:
            An authenticated Instaloader instance.

        Raises:
            ExtractionError: If the session file is missing or expired.
        """
        try:
            import instaloader  # lazy import — not always installed

            loader = instaloader.Instaloader(
                quiet=True,
                download_videos=False,
                download_video_thumbnails=False,
                download_geotags=False,
                download_comments=False,
                save_metadata=False,
            )
            loader.load_session_from_file(
                session_file.split("/")[-1].replace("instaloader_session_", ""),
                session_file,
            )
            return loader
        except FileNotFoundError:
            raise ExtractionError(
                f"Instaloader session file not found: {session_file}. "
                "Run the setup procedure in ops/account-setup.md."
            )
        except Exception as exc:
            raise ExtractionError(
                f"Failed to load Instaloader session from {session_file}: {exc}"
            ) from exc
