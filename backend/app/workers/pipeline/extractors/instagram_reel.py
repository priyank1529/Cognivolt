"""
extractors/instagram_reel.py — Instagram Reel Extractor (T4)
=============================================================
Extracts caption, metadata, and spoken audio transcript from a public
Instagram reel using Instaloader + ffmpeg + faster-whisper.

Extraction flow:
    1. Load Instaloader session from account pool
    2. Fetch reel metadata (caption, author, timestamp, hashtags)
    3. Download reel video → strip audio (ffmpeg) → delete video
    4. Transcribe audio (faster-whisper) → delete audio
    5. Combine: transcript + caption → CanonicalDocument

Quality rules:
    "full"         → both transcript and caption retrieved
    "partial"      → caption only (audio extraction failed)
    "metadata_only"→ all Instagram accounts are cooling down (rate-limited)

Class hierarchy:
    BaseExtractor
    └── BaseSocialMediaExtractor
        └── BaseInstagramExtractor
            └── InstagramReelExtractor

Usage:
    pool = InstagramAccountPool(redis_client)
    extractor = InstagramReelExtractor(content_item_id, user_id, pool)
    doc = await extractor.extract("https://www.instagram.com/reel/Cx3kLmN1234/")
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
import uuid
from pathlib import Path

from app.workers.pipeline.errors import ExtractionError, RateLimitError
from app.workers.pipeline.extractors.base import BaseInstagramExtractor, BaseVideoExtractor
from app.workers.pipeline.instagram_pool import InstagramAccountPool
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)


class InstagramReelExtractor(BaseInstagramExtractor, BaseVideoExtractor):
    """Extracts caption and audio transcript from a public Instagram reel.

    Requires an active account in the Instagram account pool (T8).
    On 429 / rate-limit: marks the current account as cooling, raises
    RateLimitError so the Celery orchestrator re-enqueues with a delay.

    Args:
        content_item_id: FK to content_items.
        user_id:         Owner's user ID.
        pool:            The Instagram account pool manager.
    """

    def __init__(
        self,
        content_item_id: uuid.UUID,
        user_id: uuid.UUID,
        pool: InstagramAccountPool,
    ) -> None:
        # Use MRO-safe super().__init__ — both parent ABCs accept (content_item_id, user_id)
        BaseInstagramExtractor.__init__(self, content_item_id, user_id)
        self._pool = pool

    async def extract(self, url: str) -> CanonicalDocument:
        """Extract Instagram reel content: caption + audio transcript.

        Args:
            url: Instagram reel URL (instagram.com/reel/{shortcode}/).

        Returns:
            CanonicalDocument with raw_text = transcript + caption.

        Raises:
            RateLimitError: If all accounts are cooling — caller re-enqueues.
            ExtractionError: On Instaloader or ffmpeg failure.
        """
        self.logger.info("InstagramReelExtractor: processing %s", url)
        shortcode = self._parse_shortcode(url)

        # Get an available account from the pool
        account = await self._pool.get_next_available()
        if account is None:
            self.logger.warning("InstagramReelExtractor: all accounts cooling → metadata_only")
            return await self._build_metadata_only(url, source_type="instagram_reel")

        video_path: Path | None = None
        audio_path: Path | None = None

        try:
            # Step 1: Load Instaloader session
            loader = self._get_instaloader(account.session_file)

            # Step 2: Fetch post metadata
            metadata = await self._run_with_timeout(
                self._fetch_reel_metadata(loader, shortcode),
                timeout_seconds=60.0,
                description="Instagram reel metadata fetch",
            )

            # Step 3: Download video → extract audio
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp = Path(tmp_dir)
                video_path, audio_path = await self._run_with_timeout(
                    self._download_and_extract_audio(loader, metadata["post"], tmp),  # type: ignore[arg-type]
                    timeout_seconds=180.0,
                    description="Instagram reel audio extraction",
                )

                # Step 4: Transcribe audio
                transcript = ""
                if audio_path and audio_path.exists():
                    try:
                        transcript = await self._transcribe_audio(audio_path)
                    except ExtractionError as exc:
                        self.logger.warning("Audio transcription failed: %s", exc)

            # Step 5: Combine transcript + caption
            parts = []
            if transcript:
                parts.append(transcript.strip())
            caption = metadata.get("caption", "")  # type: ignore[union-attr]
            if caption:
                parts.append(caption.strip())

            raw_text = "\n\n".join(parts)
            quality = "full" if transcript else "partial"

            return self._build_canonical(
                source_type="instagram_reel",
                extraction_quality=quality,  # type: ignore[arg-type]
                raw_text=self._sanitize_text(raw_text),
                title=caption[:100] if caption else f"@{metadata.get('username', '')} reel",  # type: ignore[union-attr]
                author=metadata.get("username"),  # type: ignore[union-attr]
                url=url,
                published_at=metadata.get("published_at"),  # type: ignore[union-attr]
                entity_hints=metadata.get("hashtags", []),  # type: ignore[union-attr]
                media_refs=[metadata.get("thumbnail_url", "")] if metadata.get("thumbnail_url") else [],  # type: ignore[union-attr]
            )

        except RateLimitError:
            # Mark account cooling and re-raise so orchestrator re-enqueues
            await self._pool.mark_cooling(account.username)
            raise

        except Exception as exc:
            raise ExtractionError(
                f"Instagram reel extraction failed for {url}: {exc}", url=url
            ) from exc

        finally:
            # Always release account usage stats
            await self._pool.release(account.username)
            # Temp files are inside TemporaryDirectory context — already cleaned up

    # ------------------------------------------------------------------
    # Reel metadata fetch
    # ------------------------------------------------------------------

    async def _fetch_reel_metadata(
        self, loader: object, shortcode: str
    ) -> dict[str, object]:
        """Fetch reel metadata using Instaloader.

        Runs in an executor because Instaloader is synchronous.

        Args:
            loader:    An authenticated Instaloader instance.
            shortcode: The reel's shortcode extracted from the URL.

        Returns:
            Dict with keys: post, caption, username, published_at,
            hashtags, thumbnail_url.

        Raises:
            RateLimitError: On Instagram 429 or ConnectionError.
            ExtractionError: On other Instaloader failures.
        """
        loop = asyncio.get_event_loop()

        def _fetch_sync() -> dict[str, object]:
            import instaloader  # noqa: PLC0415

            try:
                post = instaloader.Post.from_shortcode(loader.context, shortcode)  # type: ignore[attr-defined]
                caption = post.caption or ""
                hashtags = list(post.caption_hashtags) if post.caption_hashtags else []
                return {
                    "post": post,
                    "caption": caption,
                    "username": post.owner_username,
                    "published_at": post.date_utc,
                    "hashtags": hashtags,
                    "thumbnail_url": post.url,
                }
            except instaloader.exceptions.TooManyRequestsException as exc:
                raise RateLimitError(
                    f"Instagram 429 on shortcode {shortcode}",
                    platform="instagram",
                ) from exc
            except Exception as exc:
                raise ExtractionError(
                    f"Instaloader failed for shortcode {shortcode}: {exc}"
                ) from exc

        return await loop.run_in_executor(None, _fetch_sync)

    # ------------------------------------------------------------------
    # Video download + audio extraction
    # ------------------------------------------------------------------

    async def _download_and_extract_audio(
        self,
        loader: object,
        post: object,
        tmp_dir: Path,
    ) -> tuple[Path | None, Path | None]:
        """Download the reel video and strip the audio track.

        Downloads the video file to a temp directory, uses ffmpeg to
        extract only the audio stream, then deletes the video file.

        Args:
            loader:  Authenticated Instaloader instance.
            post:    Instaloader Post object.
            tmp_dir: Temp directory to store intermediate files.

        Returns:
            Tuple of (video_path, audio_path). Video is deleted after
            audio extraction. Both paths may be None on failure.
        """
        loop = asyncio.get_event_loop()
        video_path: Path | None = None

        def _download_sync() -> Path | None:
            """Download reel video synchronously."""
            import instaloader  # noqa: PLC0415

            try:
                # Download video to tmp_dir
                nonlocal loader
                original_dir = loader.dirname_pattern  # type: ignore[attr-defined]
                loader.dirname_pattern = str(tmp_dir)  # type: ignore[attr-defined]
                loader.download_post(post, target=str(tmp_dir))  # type: ignore[attr-defined]
                loader.dirname_pattern = original_dir  # type: ignore[attr-defined]

                # Find the downloaded mp4
                mp4_files = list(tmp_dir.glob("*.mp4"))
                return mp4_files[0] if mp4_files else None
            except Exception as exc:
                logger.warning("Failed to download reel video: %s", exc)
                return None

        video_path = await loop.run_in_executor(None, _download_sync)
        if not video_path:
            return None, None

        # Extract audio using ffmpeg (from BaseVideoExtractor)
        audio_path = tmp_dir / "audio.m4a"
        try:
            await self._extract_audio(video_path, audio_path)
        except ExtractionError as exc:
            self.logger.warning("ffmpeg audio extraction failed: %s", exc)
            return video_path, None
        finally:
            # Always delete video — we only need the audio
            self._cleanup_temp_files(video_path)

        return None, audio_path
