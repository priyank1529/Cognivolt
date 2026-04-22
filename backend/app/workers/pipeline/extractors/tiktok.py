"""
extractors/tiktok.py — TikTok Extractor (T12)
==============================================
Extracts caption, metadata, and transcript from public TikTok videos
and profile pages using yt-dlp (no login required for public content).

Video extraction flow:
    Step 1: yt-dlp --dump-json   → metadata (no download)
    Step 2: yt-dlp --write-subs  → native captions (VTT)
       └─ Success → extraction_quality: "full"
       └─ No captions → Step 3
    Step 3: yt-dlp audio download → faster-whisper ASR
       └─ Success → extraction_quality: "partial"
       └─ Login required / blocked → extraction_quality: "metadata_only"

Profile extraction flow:
    yt-dlp --flat-playlist → channel metadata + recent video titles
    Produces source_type: "tiktok_profile" (entity seed)

Key advantage over Instagram:
    No account pool needed. yt-dlp handles most public TikTok content
    without authentication, making this the simplest social extractor.

Class hierarchy:
    BaseExtractor
    └── BaseVideoExtractor
        ├── TikTokVideoExtractor  (concrete, videos)
        └── TikTokProfileExtractor (concrete, profiles)

Usage:
    video_ex = TikTokVideoExtractor(content_item_id, user_id)
    doc = await video_ex.extract("https://www.tiktok.com/@user/video/1234567890")

    profile_ex = TikTokProfileExtractor(content_item_id, user_id)
    doc = await profile_ex.extract("https://www.tiktok.com/@natgeo")
"""

from __future__ import annotations

import asyncio
import logging
import re
import tempfile
import uuid
from pathlib import Path

from app.workers.pipeline.errors import ExtractionError
from app.workers.pipeline.extractors.base import BaseVideoExtractor
from app.workers.pipeline.extractors.youtube import YouTubeExtractor  # reuse VTT parser
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)

# Delay range between consecutive TikTok requests (seconds)
_MIN_DELAY = 3.0
_MAX_DELAY = 5.0


# ---------------------------------------------------------------------------
# TikTokVideoExtractor
# ---------------------------------------------------------------------------

class TikTokVideoExtractor(BaseVideoExtractor):
    """Extracts TikTok video caption and transcript.

    Uses yt-dlp for both metadata and caption/audio extraction.
    No account login required for public videos.

    Args:
        content_item_id: FK to content_items.
        user_id:         Owner's user ID.
    """

    def __init__(self, content_item_id: uuid.UUID, user_id: uuid.UUID) -> None:
        super().__init__(content_item_id, user_id)
        # Reuse YouTubeExtractor's VTT parser (same format)
        self._vtt_parser = YouTubeExtractor(content_item_id, user_id)

    async def extract(self, url: str) -> CanonicalDocument:
        """Extract TikTok video using 3-step fallback chain.

        Args:
            url: TikTok video URL (@user/video/{id}).

        Returns:
            CanonicalDocument with transcript/caption as raw_text.
        """
        self.logger.info("TikTokVideoExtractor: processing %s", url)

        # Step 1: Metadata (always fetched, no download)
        metadata = await self._fetch_metadata(url)

        # Check for login-gated content
        if metadata.get("_login_required"):
            self.logger.info("TikTok login required → metadata_only: %s", url)
            return self._build_from_metadata(metadata, url, "", "metadata_only")

        # Step 2: Native captions
        transcript = await self._fetch_captions(url)
        if transcript:
            self.logger.info("TikTokVideoExtractor: captions found (full quality)")
            raw_text = self._combine_transcript_and_description(
                transcript, metadata.get("description", "")  # type: ignore[arg-type]
            )
            return self._build_from_metadata(metadata, url, raw_text, "full")

        # Step 3: Whisper ASR
        transcript = await self._fetch_whisper_transcript(url)
        if transcript:
            self.logger.info("TikTokVideoExtractor: Whisper ASR succeeded (partial quality)")
            raw_text = self._combine_transcript_and_description(
                transcript, metadata.get("description", "")  # type: ignore[arg-type]
            )
            return self._build_from_metadata(metadata, url, raw_text, "partial")

        # All tiers failed
        self.logger.warning("TikTokVideoExtractor: all tiers failed → metadata_only: %s", url)
        return self._build_from_metadata(metadata, url, "", "metadata_only")

    # ------------------------------------------------------------------
    # Metadata fetch
    # ------------------------------------------------------------------

    async def _fetch_metadata(self, url: str) -> dict[str, object]:
        """Fetch TikTok video metadata via yt-dlp --dump-json (no download).

        Args:
            url: TikTok video URL.

        Returns:
            Metadata dict with: title/description, uploader, duration,
            upload_date, thumbnail, tags. Returns {"_login_required": True}
            if login is needed.
        """
        try:
            import yt_dlp  # lazy import

            ydl_opts = {
                "skip_download": True,
                "quiet": True,
                "no_warnings": True,
            }

            loop = asyncio.get_event_loop()

            def _sync() -> dict | None:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    try:
                        return ydl.extract_info(url, download=False)
                    except yt_dlp.utils.ExtractorError as exc:
                        if "login" in str(exc).lower() or "age" in str(exc).lower():
                            return {"_login_required": True}
                        raise

            info = await loop.run_in_executor(None, _sync)
            return info or {}

        except Exception as exc:
            self.logger.warning("TikTok metadata fetch failed: %s", exc)
            return {}

    # ------------------------------------------------------------------
    # Caption fetch (yt-dlp --write-subs)
    # ------------------------------------------------------------------

    async def _fetch_captions(self, url: str) -> str | None:
        """Download TikTok auto-generated captions via yt-dlp.

        Args:
            url: TikTok video URL.

        Returns:
            Cleaned caption text, or None if no captions available.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            try:
                import yt_dlp  # lazy import

                ydl_opts = {
                    "writesubtitles": True,
                    "writeautomaticsub": True,
                    "subtitleslangs": ["en", "en-US"],
                    "subtitlesformat": "vtt",
                    "skip_download": True,
                    "outtmpl": f"{tmp_dir}/%(id)s.%(ext)s",
                    "quiet": True,
                    "no_warnings": True,
                }

                loop = asyncio.get_event_loop()
                await loop.run_in_executor(
                    None,
                    lambda: self._run_ydl_sync(ydl_opts, url),
                )

                vtt_files = list(Path(tmp_dir).glob("*.vtt"))
                if not vtt_files:
                    return None

                vtt_content = vtt_files[0].read_text(encoding="utf-8")
                # Reuse YouTubeExtractor's VTT parser
                return self._vtt_parser._parse_vtt(vtt_content) or None

            except Exception as exc:
                self.logger.debug("TikTok caption fetch failed: %s", exc)
                return None

    # ------------------------------------------------------------------
    # Whisper ASR fallback
    # ------------------------------------------------------------------

    async def _fetch_whisper_transcript(self, url: str) -> str | None:
        """Download TikTok audio and transcribe with faster-whisper.

        Args:
            url: TikTok video URL.

        Returns:
            Transcribed text, or None on failure.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            audio_path: Path | None = None
            try:
                import yt_dlp  # lazy import

                ydl_opts = {
                    "format": "bestaudio/best",
                    "outtmpl": f"{tmp_dir}/audio.%(ext)s",
                    "postprocessors": [{
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                    }],
                    "quiet": True,
                    "no_warnings": True,
                }

                loop = asyncio.get_event_loop()
                await loop.run_in_executor(
                    None,
                    lambda: self._run_ydl_sync(ydl_opts, url),
                )

                audio_files = list(Path(tmp_dir).glob("audio.*"))
                if not audio_files:
                    return None

                audio_path = audio_files[0]
                return await self._transcribe_audio(audio_path)

            except Exception as exc:
                self.logger.warning("TikTok Whisper ASR failed: %s", exc)
                return None

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _run_ydl_sync(self, opts: dict, url: str) -> None:
        """Run yt-dlp synchronously (for executor calls)."""
        import yt_dlp  # noqa: PLC0415

        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

    def _combine_transcript_and_description(
        self, transcript: str, description: str
    ) -> str:
        """Join transcript and description text into a single raw_text string.

        Args:
            transcript:  ASR or caption text.
            description: Video description / caption from metadata.

        Returns:
            Combined text with double-newline separator.
        """
        parts = [p.strip() for p in [transcript, description] if p and p.strip()]
        return "\n\n".join(parts)

    def _build_from_metadata(
        self,
        metadata: dict[str, object],
        url: str,
        raw_text: str,
        extraction_quality: str,
    ) -> CanonicalDocument:
        """Build a CanonicalDocument from TikTok metadata.

        Args:
            metadata:           yt-dlp info dict.
            url:                TikTok video URL.
            raw_text:           Combined transcript + description.
            extraction_quality: "full", "partial", or "metadata_only".

        Returns:
            Fully populated CanonicalDocument.
        """
        from datetime import datetime, timezone

        title = str(metadata.get("title") or metadata.get("description") or "")[:200]
        author = str(metadata.get("uploader") or metadata.get("channel") or "")
        duration = metadata.get("duration")
        thumbnail = metadata.get("thumbnail")
        upload_raw = metadata.get("upload_date")

        published_at = None
        if upload_raw and isinstance(upload_raw, str) and len(upload_raw) == 8:
            try:
                published_at = datetime.strptime(upload_raw, "%Y%m%d").replace(
                    tzinfo=timezone.utc
                )
            except ValueError:
                pass

        # Hashtags from description
        description = str(metadata.get("description") or "")
        hashtags = re.findall(r"#(\w+)", description)

        return self._build_canonical(
            source_type="tiktok_video",
            extraction_quality=extraction_quality,  # type: ignore[arg-type]
            raw_text=self._sanitize_text(raw_text),
            title=title,
            author=author or None,
            url=url,
            published_at=published_at,
            duration_seconds=int(duration) if duration else None,
            media_refs=[str(thumbnail)] if thumbnail else [],
            entity_hints=hashtags[:20],
        )


# ---------------------------------------------------------------------------
# TikTokProfileExtractor
# ---------------------------------------------------------------------------

class TikTokProfileExtractor(BaseVideoExtractor):
    """Extracts TikTok channel/profile metadata as an entity seed.

    Uses yt-dlp --flat-playlist to get channel info without downloading
    any videos. Produces source_type: "tiktok_profile".

    Args:
        content_item_id: FK to content_items.
        user_id:         Owner's user ID.
    """

    def __init__(self, content_item_id: uuid.UUID, user_id: uuid.UUID) -> None:
        super().__init__(content_item_id, user_id)

    async def extract(self, url: str) -> CanonicalDocument:
        """Extract TikTok profile as an entity seed document.

        Args:
            url: TikTok profile URL (tiktok.com/@username).

        Returns:
            CanonicalDocument with source_type="tiktok_profile".
        """
        self.logger.info("TikTokProfileExtractor: processing %s", url)

        try:
            import yt_dlp  # lazy import

            ydl_opts = {
                "extract_flat": True,      # playlist metadata only — no video download
                "skip_download": True,
                "quiet": True,
                "no_warnings": True,
                "playlistend": 10,         # get metadata for up to 10 recent videos
            }

            loop = asyncio.get_event_loop()

            def _sync() -> dict | None:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    return ydl.extract_info(url, download=False)

            info = await loop.run_in_executor(None, _sync)
            if not info:
                return await self._build_metadata_only(url, source_type="tiktok_profile")

            # Channel metadata
            channel_name = str(info.get("channel") or info.get("uploader") or "")
            description = str(info.get("description") or "")
            follower_count = info.get("channel_follower_count")
            thumbnail = info.get("thumbnail")

            # Recent video titles as context
            entries = info.get("entries") or []
            video_titles = [
                str(e.get("title", "")) for e in entries[:10] if e.get("title")
            ]

            # Build raw_text from description + video titles
            parts = []
            if description:
                parts.append(description.strip())
            if video_titles:
                parts.append("Recent videos:\n" + "\n".join(f"• {t}" for t in video_titles))
            raw_text = "\n\n".join(parts)

            quality = "full" if raw_text else "metadata_only"

            return self._build_canonical(
                source_type="tiktok_profile",
                extraction_quality=quality,  # type: ignore[arg-type]
                raw_text=self._sanitize_text(raw_text),
                title=channel_name,
                author=channel_name or None,
                url=url,
                media_refs=[str(thumbnail)] if thumbnail else [],
                entity_hints=[],
            )

        except Exception as exc:
            self.logger.warning("TikTok profile extraction failed: %s → metadata_only", exc)
            return await self._build_metadata_only(url, source_type="tiktok_profile")
