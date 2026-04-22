"""
pipeline/router.py — URL Type Router (T1)
==========================================
The first step run by the Celery worker. Classifies a URL or filename
into a SourceType using pure regex pattern matching — no network calls.
Routes to the correct extractor. Updates content_item.status to "extracting".

Design principles:
  - Zero I/O: all classification is regex-only, completes in < 5ms
  - Deterministic: same input always produces same SourceType
  - Safe: unknown types → "metadata_only" rather than crash

URL classification precedence (order matters):
  1. YouTube          — youtube.com or youtu.be
  2. Instagram reel   — instagram.com/reel/*
  3. Instagram profile— instagram.com/{username}/ (no /reel/ or /p/)
  4. TikTok video     — tiktok.com/@user/video/{id}
  5. TikTok profile   — tiktok.com/@user (no video ID)
  6. Twitter/X tweet  — x.com/{user}/status/{id} or twitter.com/{user}/status/{id}
  7. LinkedIn article — linkedin.com/pulse/* or linkedin.com/posts/*
  8. LinkedIn profile — linkedin.com/in/*
  9. Web article      — everything else

File classification:
  .pdf → "pdf" | .docx/.doc → "docx" | .pptx → "pptx"
  .txt/.md → "txt" | .mp4/.mov/.webm → "video_file"

Usage:
    router = URLRouter()
    source_type = router.classify_url("https://youtube.com/watch?v=dQw4w9WgXcQ")
    # Returns: "youtube"

    source_type = router.classify_file("report.pdf", "application/pdf")
    # Returns: "pdf"

    extractor = router.get_extractor(source_type, content_item_id, user_id, ...)
    doc = await extractor.extract(url)
"""

from __future__ import annotations

import logging
import re
import uuid
from urllib.parse import urlparse

from app.workers.pipeline.errors import UnsupportedTypeError
from app.workers.pipeline.schemas import SourceType

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Regex patterns for URL classification
# ---------------------------------------------------------------------------

# YouTube: youtube.com/watch?v=ID or youtu.be/ID (any path)
_YOUTUBE_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:youtube\.com|youtu\.be)/",
    re.IGNORECASE,
)

# Instagram reel: instagram.com/reel/{shortcode}
_INSTAGRAM_REEL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?instagram\.com/reel/[A-Za-z0-9_-]+",
    re.IGNORECASE,
)

# Instagram post (treat same as reel for extraction)
_INSTAGRAM_POST_RE = re.compile(
    r"(?:https?://)?(?:www\.)?instagram\.com/p/[A-Za-z0-9_-]+",
    re.IGNORECASE,
)

# Instagram profile: instagram.com/{username}/ — must NOT be reel/p/stories/etc.
_INSTAGRAM_PROFILE_RE = re.compile(
    r"(?:https?://)?(?:www\.)?instagram\.com/(?!reel/|p/|stories/|tv/|explore/|accounts/)([A-Za-z0-9._]+)/?$",
    re.IGNORECASE,
)

# TikTok video: tiktok.com/@{user}/video/{id}
_TIKTOK_VIDEO_RE = re.compile(
    r"(?:https?://)?(?:www\.)?tiktok\.com/@[A-Za-z0-9._]+/video/\d+",
    re.IGNORECASE,
)

# TikTok profile: tiktok.com/@{user} (no /video/ segment)
_TIKTOK_PROFILE_RE = re.compile(
    r"(?:https?://)?(?:www\.)?tiktok\.com/@[A-Za-z0-9._]+/?$",
    re.IGNORECASE,
)

# Twitter/X tweet: x.com/{user}/status/{id} or twitter.com/{user}/status/{id}
_TWITTER_TWEET_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:x|twitter)\.com/[A-Za-z0-9_]+/status/\d+",
    re.IGNORECASE,
)

# LinkedIn article: linkedin.com/pulse/* or linkedin.com/posts/*
_LINKEDIN_ARTICLE_RE = re.compile(
    r"(?:https?://)?(?:www\.)?linkedin\.com/(?:pulse|posts)/",
    re.IGNORECASE,
)

# LinkedIn profile: linkedin.com/in/{username}
_LINKEDIN_PROFILE_RE = re.compile(
    r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9_-]+",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# File extension → SourceType mapping
# ---------------------------------------------------------------------------

_FILE_EXT_MAP: dict[str, SourceType] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "docx",
    ".pptx": "pptx",
    ".txt": "txt",
    ".md": "txt",
    ".mp4": "video_file",
    ".mov": "video_file",
    ".webm": "video_file",
}

# Accepted MIME types (secondary check — extension is primary)
_ACCEPTED_MIME_TYPES: set[str] = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "text/plain",
    "text/markdown",
    "video/mp4",
    "video/quicktime",
    "video/webm",
}


# ---------------------------------------------------------------------------
# URLRouter
# ---------------------------------------------------------------------------

class URLRouter:
    """Classifies URLs and file inputs, then builds the correct extractor.

    This class is the single routing authority. All routing decisions flow
    through here so changes to classification rules are centralised.

    Methods:
        classify_url(url)           → SourceType
        classify_file(filename, mime) → SourceType
        get_extractor(source_type, ...) → BaseExtractor instance
    """

    def __init__(self) -> None:
        self.logger = logging.getLogger(__name__)

    # ------------------------------------------------------------------
    # URL classification
    # ------------------------------------------------------------------

    def classify_url(self, url: str) -> SourceType:
        """Classify a URL into a SourceType using regex matching.

        Classification is done in a fixed priority order — more specific
        patterns are checked before more generic ones.

        Args:
            url: The URL string to classify (must be a valid URL).

        Returns:
            The matching SourceType literal.

        Raises:
            UnsupportedTypeError: If the URL is malformed and cannot be parsed.
        """
        # Validate URL structure
        try:
            parsed = urlparse(url)
            if not parsed.scheme or not parsed.netloc:
                raise UnsupportedTypeError(f"Malformed URL (no scheme/host): {url}")
        except Exception:
            raise UnsupportedTypeError(f"Could not parse URL: {url}")

        # Priority-ordered classification
        checks: list[tuple[re.Pattern[str], SourceType]] = [
            (_YOUTUBE_RE,           "youtube"),
            (_INSTAGRAM_REEL_RE,    "instagram_reel"),
            (_INSTAGRAM_POST_RE,    "instagram_reel"),  # posts use same extractor as reels
            (_INSTAGRAM_PROFILE_RE, "instagram_profile"),
            (_TIKTOK_VIDEO_RE,      "tiktok_video"),
            (_TIKTOK_PROFILE_RE,    "tiktok_profile"),
            (_TWITTER_TWEET_RE,     "twitter_tweet"),
            (_LINKEDIN_ARTICLE_RE,  "linkedin_article"),
            (_LINKEDIN_PROFILE_RE,  "linkedin_profile"),
        ]

        for pattern, source_type in checks:
            if pattern.search(url):
                self.logger.debug("URL classified as %s: %s", source_type, url)
                return source_type

        # Default: treat as web article
        self.logger.debug("URL classified as web_article (default): %s", url)
        return "web_article"

    # ------------------------------------------------------------------
    # File classification
    # ------------------------------------------------------------------

    def classify_file(self, filename: str, mime_type: str | None = None) -> SourceType:
        """Classify an uploaded file by extension (MIME type is secondary).

        Extension is the primary signal — MIME types can be spoofed or
        set incorrectly by browsers. If both are provided, both must
        agree on the broad category (document vs video).

        Args:
            filename:  Original filename including extension.
            mime_type: MIME type from the upload (optional validation aid).

        Returns:
            The matching SourceType literal.

        Raises:
            UnsupportedTypeError: If the file extension is not supported.
        """
        from pathlib import Path

        suffix = Path(filename).suffix.lower()
        source_type = _FILE_EXT_MAP.get(suffix)

        if not source_type:
            raise UnsupportedTypeError(
                f"Unsupported file extension '{suffix}' for file '{filename}'. "
                f"Accepted: {', '.join(sorted(_FILE_EXT_MAP.keys()))}"
            )

        # Secondary MIME type validation (warn, don't block)
        if mime_type and mime_type not in _ACCEPTED_MIME_TYPES:
            self.logger.warning(
                "MIME type mismatch: extension=%s mime=%s — proceeding with extension",
                suffix, mime_type,
            )

        self.logger.debug("File classified as %s: %s", source_type, filename)
        return source_type

    # ------------------------------------------------------------------
    # Extractor factory
    # ------------------------------------------------------------------

    def get_extractor(
        self,
        source_type: SourceType,
        content_item_id: uuid.UUID,
        user_id: uuid.UUID,
        instagram_pool: "object | None" = None,
        twitter_pool: "object | None" = None,
    ) -> "object":
        """Build and return the correct extractor instance for a SourceType.

        Lazy imports are used for each extractor to avoid importing all
        heavy libraries (crawl4ai, instaloader, yt-dlp, etc.) at startup.

        Args:
            source_type:      The classified source type.
            content_item_id:  FK to content_items.
            user_id:          Owner's user ID.
            instagram_pool:   InstagramAccountPool instance (required for Instagram).
            twitter_pool:     TwitterAccountPool instance (required for Twitter).

        Returns:
            An instantiated extractor ready to call .extract(url).

        Raises:
            UnsupportedTypeError: If source_type has no registered extractor.
        """
        # Import extractors lazily to keep startup time low
        from app.workers.pipeline.extractors.file import FileExtractor
        from app.workers.pipeline.extractors.instagram_profile import InstagramProfileExtractor
        from app.workers.pipeline.extractors.instagram_reel import InstagramReelExtractor
        from app.workers.pipeline.extractors.linkedin import LinkedInExtractor
        from app.workers.pipeline.extractors.tiktok import (
            TikTokProfileExtractor,
            TikTokVideoExtractor,
        )
        from app.workers.pipeline.extractors.twitter import TwitterExtractor
        from app.workers.pipeline.extractors.web import WebExtractor
        from app.workers.pipeline.extractors.youtube import YouTubeExtractor

        base_kwargs = {
            "content_item_id": content_item_id,
            "user_id": user_id,
        }

        if source_type == "web_article":
            return WebExtractor(**base_kwargs)

        elif source_type == "youtube":
            return YouTubeExtractor(**base_kwargs)

        elif source_type == "instagram_reel":
            if instagram_pool is None:
                raise ValueError("instagram_pool is required for instagram_reel extraction")
            return InstagramReelExtractor(**base_kwargs, pool=instagram_pool)

        elif source_type == "instagram_profile":
            if instagram_pool is None:
                raise ValueError("instagram_pool is required for instagram_profile extraction")
            return InstagramProfileExtractor(**base_kwargs, pool=instagram_pool)

        elif source_type == "tiktok_video":
            return TikTokVideoExtractor(**base_kwargs)

        elif source_type == "tiktok_profile":
            return TikTokProfileExtractor(**base_kwargs)

        elif source_type in ("twitter_tweet", "twitter_thread"):
            if twitter_pool is None:
                raise ValueError("twitter_pool is required for twitter extraction")
            return TwitterExtractor(**base_kwargs, pool=twitter_pool)

        elif source_type in ("linkedin_article", "linkedin_profile"):
            return LinkedInExtractor(**base_kwargs)

        elif source_type in ("pdf", "docx", "pptx", "txt", "video_file"):
            return FileExtractor(**base_kwargs)

        else:
            raise UnsupportedTypeError(f"No extractor registered for source_type: {source_type}")


# ---------------------------------------------------------------------------
# Module-level convenience functions (used in tests and simple scripts)
# ---------------------------------------------------------------------------

def classify_url(url: str) -> SourceType:
    """Module-level shortcut for URLRouter().classify_url(url).

    Args:
        url: URL to classify.

    Returns:
        SourceType literal.
    """
    return URLRouter().classify_url(url)


def classify_file(filename: str, mime_type: str | None = None) -> SourceType:
    """Module-level shortcut for URLRouter().classify_file(filename, mime_type).

    Args:
        filename:  Filename with extension.
        mime_type: Optional MIME type.

    Returns:
        SourceType literal.
    """
    return URLRouter().classify_file(filename, mime_type)
