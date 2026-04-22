"""
extractors/youtube.py — YouTube Extractor (T3)
===============================================
Extracts video metadata and transcript from any YouTube URL using a
3-tier fallback chain:

    Tier 1: youtube-transcript-api (free, instant, no download)
       └─ Success → extraction_quality: "full"
       └─ Fail    → Tier 2

    Tier 2: yt-dlp subtitle file download (VTT, no video download)
       └─ Success → extraction_quality: "full"
       └─ Fail    → Tier 3

    Tier 3: yt-dlp audio-only + faster-whisper ASR
       └─ Success → extraction_quality: "partial"
       └─ Fail    → extraction_quality: "metadata_only"

Class hierarchy:
    BaseExtractor
    └── BaseVideoExtractor
        └── YouTubeExtractor

Usage:
    extractor = YouTubeExtractor(content_item_id=..., user_id=...)
    doc = await extractor.extract("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
"""

from __future__ import annotations

import json
import logging
import re
import tempfile
import uuid
from pathlib import Path

from app.workers.pipeline.errors import ExtractionError
from app.workers.pipeline.extractors.base import BaseVideoExtractor
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)

# Path to the YouTube cookies JSON file (Chrome extension export format).
# Never commit this file — it is listed in .gitignore under backend/secrets/.
_COOKIES_PATH = Path(__file__).parent.parent.parent.parent.parent / "secrets" / "youtube_cookies.json"


class YouTubeExtractor(BaseVideoExtractor):
    """Extracts YouTube video metadata and transcript using a 4-tier approach.

    Tier 0: YouTube Data API v3 (optional, requires API key — fastest path).
    Tier 1: youtube-transcript-api (InnerTube, IP-blocked on cloud hosting).
    Tier 2: yt-dlp subtitle file (same IP block issue).
    Tier 3: Audio download + Whisper ASR (CPU-bound, slow).

    Metadata (title, channel, duration) is always fetched in parallel with
    Tier 1 to minimise sequential latency.

    Args:
        content_item_id: FK to content_items.
        user_id:         Owner's user ID.
    """

    # ------------------------------------------------------------------
    # Tier 0 — YouTube Data API v3 (optional, fastest)
    # ------------------------------------------------------------------

    async def _tier0_youtube_api(self, video_id: str, url: str) -> CanonicalDocument | None:
        """Fetch metadata and transcript via YouTube Data API v3 + timedtext.

        This is the fastest tier when youtube_api_key is configured — no
        download required, uses Google's official API.

        Args:
            video_id: YouTube video ID.
            url: Original URL (for CanonicalDocument).

        Returns:
            CanonicalDocument with extraction_quality="full" if both metadata
            and timedtext are available, or None if the API key is missing or
            timedtext is not available (falls through to Tier 1).
        """
        from app.config import settings

        if not settings.youtube_api_key:
            return None

        import httpx

        try:
            # Fetch video metadata via YouTube Data API v3
            api_url = "https://www.googleapis.com/youtube/v3/videos"
            params = {
                "id": video_id,
                "key": settings.youtube_api_key,
                "part": "snippet",
                "fields": "items(snippet(title,description,channelTitle,publishedAt))",
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                api_resp = await client.get(api_url, params=params)

            if api_resp.status_code != 200:
                self.logger.debug("YouTube Data API v3 returned %s", api_resp.status_code)
                return None

            data = api_resp.json()
            items = data.get("items", [])
            if not items:
                return None

            snippet = items[0].get("snippet", {})
            metadata = {
                "title": snippet.get("title", ""),
                "description": snippet.get("description", ""),
                "uploader": snippet.get("channelTitle", ""),
            }

            # Try to fetch VTT timedtext captions
            vtt_text = await self._fetch_timedtext(video_id)
            if not vtt_text:
                return None

            return self._build_from_metadata(
                metadata=metadata,
                url=url,
                raw_text=vtt_text,
                extraction_quality="full",
            )

        except Exception as exc:
            self.logger.debug("YouTubeExtractor: Tier 0 (Data API) failed: %s", exc)
            return None

    async def _fetch_timedtext(self, video_id: str) -> str | None:
        """Fetch YouTube timedtext VTT captions via the public timedtext API.

        This endpoint does not require authentication and works for many videos
        that have manually uploaded or auto-generated captions.

        Args:
            video_id: YouTube video ID.

        Returns:
            Parsed VTT text, or None if captions are unavailable.
        """
        import httpx

        timedtext_url = (
            f"https://www.youtube.com/api/timedtext?"
            f"v={video_id}&lang=en&fmt=vtt"
        )
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(timedtext_url)
            if resp.status_code != 200:
                return None
            vtt_raw = resp.text
            return self._parse_vtt(vtt_raw)
        except Exception:
            return None

    @staticmethod
    def _parse_iso8601_duration(duration: str) -> int | None:
        """Parse ISO 8601 duration string to total seconds.

        Examples:
            "PT1H2M3S"  → 3723
            "PT2H30M"   → 9000
            "PT45S"     → 45

        Args:
            duration: ISO 8601 duration string (e.g. "PT1H2M3S").

        Returns:
            Total seconds, or None if the string cannot be parsed.
        """
        import re

        match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration)
        if not match:
            return None
        hours = int(match.group(1) or 0)
        minutes = int(match.group(2) or 0)
        seconds = int(match.group(3) or 0)
        return hours * 3600 + minutes * 60 + seconds

    def __init__(self, content_item_id: uuid.UUID, user_id: uuid.UUID) -> None:
        super().__init__(content_item_id, user_id)

    async def extract(self, url: str) -> CanonicalDocument:
        """Extract YouTube video content with 4-tier transcript fallback.

        Tier 0 (YouTube Data API v3): Fast API lookup for metadata + timedtext.
        Tier 1 (youtube-transcript-api): Free Python library (InnerTube, IP-blocked on cloud).
        Tier 2 (yt-dlp subtitle download): Fallback subtitle file fetch.
        Tier 3 (Whisper ASR): Audio download + local transcription.

        Args:
            url: A YouTube video URL (youtube.com/watch?v= or youtu.be/).

        Returns:
            CanonicalDocument with transcript as raw_text.
        """
        self.logger.info("YouTubeExtractor: processing %s", url)

        # Extract video ID first for use in transcript APIs
        video_id = self._parse_video_id(url)
        if not video_id:
            raise ExtractionError(f"Could not parse YouTube video ID from: {url}", url=url)

        # --- Tier 0: YouTube Data API v3 (optional, fastest) ---
        doc = await self._tier0_youtube_api(video_id, url)
        if doc:
            return doc

        # Parallel: metadata fetch and Tier 1 transcript both start together.
        # This saves ~30s of sequential latency on a cold run.
        import asyncio

        metadata_result, tier1_transcript = await asyncio.gather(
            self._run_with_timeout(
                self._fetch_metadata(url),
                timeout_seconds=30.0,
                description="YouTube metadata fetch",
            ),
            self._run_with_timeout(
                self._tier1_transcript_api(video_id),
                timeout_seconds=15.0,
                description="YouTube Tier 1 transcript API",
            ),
            return_exceptions=True,
        )
        metadata: dict[str, object] = metadata_result if not isinstance(metadata_result, Exception) else {}
        tier1_exc = tier1_transcript if isinstance(tier1_transcript, Exception) else None
        transcript = None if tier1_exc else tier1_transcript  # type: ignore[assignment]

        if tier1_exc:
            self.logger.debug("YouTubeExtractor: Tier 1 timed out or errored after 15s: %s", tier1_exc)

        if transcript:
            self.logger.info("YouTubeExtractor: Tier 1 (transcript API) succeeded")
            return self._build_from_metadata(
                metadata=metadata,  # type: ignore[arg-type]
                url=url,
                raw_text=transcript,
                extraction_quality="full",
            )

        # --- Tier 2: yt-dlp subtitle file (25s timeout) ---
        try:
            transcript = await self._run_with_timeout(
                self._tier2_subtitle_file(url),
                timeout_seconds=25.0,
                description="YouTube Tier 2 subtitle file",
            )
        except ExtractionError:
            self.logger.debug("YouTubeExtractor: Tier 2 timed out after 25s")
            transcript = None

        if transcript:
            self.logger.info("YouTubeExtractor: Tier 2 (subtitle file) succeeded")
            return self._build_from_metadata(
                metadata=metadata,  # type: ignore[arg-type]
                url=url,
                raw_text=transcript,
                extraction_quality="full",
            )

        # --- Tier 3: audio download + Whisper ---
        transcript = await self._tier3_whisper_asr(url)
        if transcript:
            self.logger.info("YouTubeExtractor: Tier 3 (Whisper ASR) succeeded")
            return self._build_from_metadata(
                metadata=metadata,  # type: ignore[arg-type]
                url=url,
                raw_text=transcript,
                extraction_quality="partial",
            )

        # All tiers failed — metadata only
        self.logger.warning("YouTubeExtractor: all tiers failed → metadata_only for %s", url)
        return self._build_from_metadata(
            metadata=metadata,  # type: ignore[arg-type]
            url=url,
            raw_text="",
            extraction_quality="metadata_only",
        )

    # ------------------------------------------------------------------
    # Cookie helpers
    # ------------------------------------------------------------------

    def _load_cookies_dict(self) -> dict[str, str]:
        """Load YouTube cookies as a plain name→value dict.

        Used by youtube-transcript-api which accepts a simple dict.

        Returns:
            Dict of cookie name → value, or empty dict if file missing.
        """
        if not _COOKIES_PATH.exists():
            return {}
        try:
            entries = json.loads(_COOKIES_PATH.read_text(encoding="utf-8"))
            return {e["name"]: e["value"] for e in entries if "name" in e and "value" in e}
        except Exception as exc:
            self.logger.warning("Failed to load YouTube cookies: %s", exc)
            return {}

    def _write_netscape_cookies(self, tmp_dir: str) -> Path | None:
        """Convert JSON cookies to a Netscape-format file for yt-dlp.

        yt-dlp expects a tab-separated Netscape cookie file:
            domain  includeSubdomains  path  secure  expiry  name  value

        Args:
            tmp_dir: Directory to write the temporary cookie file into.

        Returns:
            Path to the written file, or None if cookies unavailable.
        """
        if not _COOKIES_PATH.exists():
            return None
        try:
            entries = json.loads(_COOKIES_PATH.read_text(encoding="utf-8"))
            lines = ["# Netscape HTTP Cookie File"]
            for e in entries:
                domain = e.get("domain", ".youtube.com")
                include_sub = "TRUE" if domain.startswith(".") else "FALSE"
                path = e.get("path", "/")
                secure = "TRUE" if e.get("secure", False) else "FALSE"
                expiry = int(e.get("expirationDate", 0))
                name = e.get("name", "")
                value = e.get("value", "")
                lines.append(f"{domain}\t{include_sub}\t{path}\t{secure}\t{expiry}\t{name}\t{value}")
            cookie_file = Path(tmp_dir) / "youtube_cookies.txt"
            cookie_file.write_text("\n".join(lines), encoding="utf-8")
            return cookie_file
        except Exception as exc:
            self.logger.warning("Failed to write Netscape cookies: %s", exc)
            return None

    # ------------------------------------------------------------------
    # Tier 1 — youtube-transcript-api
    # ------------------------------------------------------------------

    async def _tier1_transcript_api(self, video_id: str) -> str | None:
        """Fetch transcript using youtube-transcript-api (v1.x API).

        This is the fastest and cheapest method — no downloads, no ASR.
        Works for any video with auto-generated or manual captions.

        Args:
            video_id: YouTube video ID (e.g. "dQw4w9WgXcQ").

        Returns:
            Cleaned transcript text, or None if unavailable.
        """
        try:
            import asyncio
            from youtube_transcript_api import YouTubeTranscriptApi  # lazy import

            import requests as _requests
            cookies = self._load_cookies_dict()
            session = _requests.Session()
            if cookies:
                session.cookies.update(cookies)
            api = YouTubeTranscriptApi(http_client=session)

            loop = asyncio.get_event_loop()
            transcript_obj = await loop.run_in_executor(
                None,
                lambda: api.fetch(video_id, languages=["en", "en-US", "en-GB", "a.en"]),
            )
            entries = list(transcript_obj)
            if not entries:
                return None
            transcript = " ".join(entry.text.strip() for entry in entries)
            return self._sanitize_text(transcript)

        except Exception as exc:
            self.logger.debug("Tier 1 transcript API failed for %s: %s", video_id, exc)
            return None

    # ------------------------------------------------------------------
    # Tier 2 — yt-dlp subtitle file
    # ------------------------------------------------------------------

    async def _tier2_subtitle_file(self, url: str) -> str | None:
        """Download VTT subtitle file via yt-dlp and parse to clean text.

        No video is downloaded — only the subtitle file (VTT format).
        The VTT file is immediately deleted after parsing.

        Args:
            url: YouTube video URL.

        Returns:
            Cleaned subtitle text, or None if no subtitles available.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            vtt_path: Path | None = None
            try:
                import yt_dlp  # lazy import

                cookie_file = self._write_netscape_cookies(tmp_dir)
                ydl_opts = {
                    "writesubtitles": True,
                    "writeautomaticsub": True,
                    "subtitleslangs": ["en", "en-US"],
                    "subtitlesformat": "vtt",
                    "skip_download": True,
                    "outtmpl": f"{tmp_dir}/%(id)s.%(ext)s",
                    "quiet": True,
                    "no_warnings": True,
                    "js_runtimes": {"node": {}},
                    "remote_components": ["ejs:github"],
                }
                if cookie_file:
                    ydl_opts["cookiefile"] = str(cookie_file)

                import asyncio
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(
                    None,
                    lambda: self._run_ytdlp_sync(ydl_opts, url),
                )

                # Find the downloaded VTT file
                vtt_files = list(Path(tmp_dir).glob("*.vtt"))
                if not vtt_files:
                    return None

                vtt_path = vtt_files[0]
                transcript = self._parse_vtt(vtt_path.read_text(encoding="utf-8"))
                return self._sanitize_text(transcript) if transcript else None

            except Exception as exc:
                self.logger.debug("Tier 2 subtitle file failed for %s: %s", url, exc)
                return None

    # ------------------------------------------------------------------
    # Tier 3 — audio download + faster-whisper
    # ------------------------------------------------------------------

    async def _tier3_whisper_asr(self, url: str) -> str | None:
        """Download audio-only and transcribe with faster-whisper.

        Downloads the best available audio format (no video), transcribes
        it using faster-whisper (small model), then deletes the audio file.

        Args:
            url: YouTube video URL.

        Returns:
            Transcribed text, or None if audio download or ASR fails.
        """
        audio_path: Path | None = None
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                import asyncio
                import yt_dlp  # lazy import

                cookie_file = self._write_netscape_cookies(tmp_dir)
                out_template = f"{tmp_dir}/audio.%(ext)s"
                ydl_opts = {
                    "format": "bestaudio/best",
                    "outtmpl": out_template,
                    "postprocessors": [{
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                    }],
                    "quiet": True,
                    "no_warnings": True,
                    "js_runtimes": {"node": {}},
                    "remote_components": ["ejs:github"],
                }
                if cookie_file:
                    ydl_opts["cookiefile"] = str(cookie_file)

                loop = asyncio.get_event_loop()
                await loop.run_in_executor(
                    None,
                    lambda: self._run_ytdlp_sync(ydl_opts, url),
                )

                audio_files = list(Path(tmp_dir).glob("audio.*"))
                if not audio_files:
                    return None

                audio_path = audio_files[0]
                transcript = await self._transcribe_audio(audio_path)
                return self._sanitize_text(transcript) if transcript else None

        except Exception as exc:
            self.logger.warning("Tier 3 Whisper ASR failed for %s: %s", url, exc)
            return None
        finally:
            # Audio file is inside temp dir — TemporaryDirectory handles cleanup
            pass

    # ------------------------------------------------------------------
    # Metadata fetcher
    # ------------------------------------------------------------------

    async def _fetch_metadata(self, url: str) -> dict[str, object]:
        """Fetch video metadata via yt-dlp --dump-json (no download).

        Args:
            url: YouTube video URL.

        Returns:
            Dict containing: title, channel, duration, upload_date, thumbnail, etc.
            Returns empty dict on failure so extraction can still proceed.
        """
        try:
            import asyncio
            import yt_dlp  # lazy import

            with tempfile.TemporaryDirectory() as tmp_dir:
                cookie_file = self._write_netscape_cookies(tmp_dir)
                ydl_opts = {
                    "skip_download": True,
                    "quiet": True,
                    "no_warnings": True,
                    "extract_flat": False,
                    "js_runtimes": {"node": {}},
                    "remote_components": ["ejs:github"],
                }
                if cookie_file:
                    ydl_opts["cookiefile"] = str(cookie_file)

                loop = asyncio.get_event_loop()
                # process=False skips format resolution — we only need title/author/duration
                info = await loop.run_in_executor(
                    None,
                    lambda: self._dump_json_sync(ydl_opts, url),
                )
            return info or {}

        except Exception as exc:
            self.logger.warning("YouTube metadata fetch failed for %s: %s", url, exc)
            return {}

    # ------------------------------------------------------------------
    # Synchronous yt-dlp helpers (run in executor)
    # ------------------------------------------------------------------

    def _run_ytdlp_sync(self, opts: dict, url: str) -> None:
        """Run yt-dlp download synchronously (for executor calls).

        Args:
            opts: yt-dlp options dict.
            url:  The URL to process.
        """
        import yt_dlp  # noqa: PLC0415

        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

    def _dump_json_sync(self, opts: dict, url: str) -> dict | None:
        """Run yt-dlp extract_info (no download) synchronously.

        Args:
            opts: yt-dlp options dict.
            url:  The URL to inspect.

        Returns:
            Info dict from yt-dlp, or None on failure.
        """
        import yt_dlp  # noqa: PLC0415

        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(url, download=False, process=False)

    # ------------------------------------------------------------------
    # VTT subtitle parser
    # ------------------------------------------------------------------

    def _parse_vtt(self, vtt_content: str) -> str:
        """Parse a VTT subtitle file into clean plain text.

        Removes timing lines, cue identifiers, positioning tags, and
        duplicate segments that appear from auto-generated captions.

        Args:
            vtt_content: Raw VTT file content as a string.

        Returns:
            Clean transcript text with duplicates removed.
        """
        lines = vtt_content.splitlines()
        texts: list[str] = []
        seen: set[str] = set()

        for line in lines:
            line = line.strip()
            # Skip VTT header and timing lines
            if line.startswith("WEBVTT") or "-->" in line or not line:
                continue
            # Skip numeric cue identifiers
            if line.isdigit():
                continue
            # Remove inline tags like <00:00:01.234>, <c>, </c>
            cleaned = re.sub(r"<[^>]+>", "", line).strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                texts.append(cleaned)

        return " ".join(texts)

    # ------------------------------------------------------------------
    # Video ID parser
    # ------------------------------------------------------------------

    def _parse_video_id(self, url: str) -> str | None:
        """Extract the YouTube video ID from a URL.

        Handles formats:
          - youtube.com/watch?v=ID
          - youtu.be/ID
          - youtube.com/embed/ID
          - youtube.com/shorts/ID

        Args:
            url: YouTube URL.

        Returns:
            Video ID string, or None if not found.
        """
        patterns = [
            r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})",
        ]
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None

    # ------------------------------------------------------------------
    # CanonicalDocument builder from metadata dict
    # ------------------------------------------------------------------

    def _build_from_metadata(
        self,
        metadata: dict[str, object],
        url: str,
        raw_text: str,
        extraction_quality: str,
    ) -> CanonicalDocument:
        """Build a CanonicalDocument from yt-dlp metadata + transcript.

        Args:
            metadata:           yt-dlp info dict.
            url:                Original YouTube URL.
            raw_text:           Transcript or empty string.
            extraction_quality: "full", "partial", or "metadata_only".

        Returns:
            Fully populated CanonicalDocument.
        """
        from datetime import datetime, timezone

        title = str(metadata.get("title", ""))
        author = str(metadata.get("uploader") or metadata.get("channel") or "")
        duration = metadata.get("duration")  # seconds as int/float
        thumbnail = metadata.get("thumbnail")

        # Parse upload date (yt-dlp format: "YYYYMMDD")
        upload_raw = metadata.get("upload_date")
        published_at = None
        if upload_raw and isinstance(upload_raw, str) and len(upload_raw) == 8:
            try:
                published_at = datetime.strptime(upload_raw, "%Y%m%d").replace(
                    tzinfo=timezone.utc
                )
            except ValueError:
                pass

        # Build entity hints from tags and categories
        tags = metadata.get("tags") or []
        categories = metadata.get("categories") or []
        entity_hints = [str(t) for t in tags + categories if t][:20]

        return self._build_canonical(
            source_type="youtube",
            extraction_quality=extraction_quality,  # type: ignore[arg-type]
            raw_text=raw_text,
            title=title,
            author=author or None,
            url=url,
            published_at=published_at,
            duration_seconds=int(duration) if duration else None,
            media_refs=[str(thumbnail)] if thumbnail else [],
            entity_hints=entity_hints,
        )
