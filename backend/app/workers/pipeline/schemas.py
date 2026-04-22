"""
pipeline/schemas.py — Canonical Document Schema
================================================
Defines the single shared contract between the ingestion layer and the
AI processing pipeline. Every extractor — regardless of source type —
must produce a CanonicalDocument before handing off to downstream agents.

This schema is the central pillar of the ingestion layer: making the rest
of the pipeline source-agnostic by normalising all content into one shape.

Usage:
    from app.workers.pipeline.schemas import CanonicalDocument, SourceType

    doc = CanonicalDocument(
        source_type="youtube",
        raw_text="Full transcript...",
        title="Video Title",
        content_item_id=uuid.UUID("..."),
        user_id=uuid.UUID("..."),
        extraction_quality="full",
    )
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# SourceType — all supported ingestion sources
# ---------------------------------------------------------------------------

SourceType = Literal[
    "web_article",        # Generic web page / blog article
    "youtube",            # YouTube video (transcript-based)
    "instagram_reel",     # Instagram Reel (caption + audio transcript)
    "instagram_profile",  # Instagram Profile (entity seed)
    "tiktok_video",       # TikTok video (caption + audio transcript)
    "tiktok_profile",     # TikTok Profile (entity seed)
    "twitter_tweet",      # Single Twitter/X tweet
    "twitter_thread",     # Twitter/X thread (multiple tweets joined)
    "linkedin_article",   # LinkedIn article or post
    "linkedin_profile",   # LinkedIn Profile (entity seed)
    "pdf",                # PDF file upload
    "docx",               # Word document file upload
    "pptx",               # PowerPoint file upload
    "txt",                # Plain text / markdown file upload
    "video_file",         # Video file upload (mp4/mov/webm → Whisper)
]

# ---------------------------------------------------------------------------
# ExtractionQuality — accuracy signal for downstream AI agents
# ---------------------------------------------------------------------------

ExtractionQuality = Literal["full", "partial", "metadata_only"]


# ---------------------------------------------------------------------------
# CanonicalDocument — the universal output of all extractors
# ---------------------------------------------------------------------------

class CanonicalDocument(BaseModel):
    """Universal document produced by every extractor.

    All fields must be set by the extractor or the normaliser.
    The AI pipeline agents (summarisation, entities, classifier, embeddings)
    consume this document and adapt their behaviour based on
    ``extraction_quality`` and ``source_type``.

    Fields:
        source_type:         Which extractor produced this document.
        raw_text:            Full extracted text. Empty string for metadata_only.
        title:               Title, video name, filename, etc.
        author:              Author / channel / username. None if unavailable.
        url:                 Source URL. None for pure file uploads.
        published_at:        Publication or upload date. None if unavailable.
        duration_seconds:    Length in seconds for audio/video sources.
        extraction_quality:  Signal to downstream: full | partial | metadata_only.
        media_refs:          Thumbnail URL, video URL, etc. (informational).
        entity_hints:        Hashtags, channel tags — feeds entity extractor.
        user_note:           User-provided annotation passed through from capture.
        content_item_id:     FK to content_items table — always required.
        user_id:             Owner — never process cross-user. Always required.
        needs_chunking:      Set by normaliser when word count > threshold.
    """

    source_type: SourceType
    raw_text: str = Field(default="", description="Full extracted body text.")
    title: str = Field(default="", description="Document title or filename.")
    author: str | None = Field(default=None, description="Author, channel, or username.")
    url: str | None = Field(default=None, description="Source URL — None for file uploads.")
    published_at: datetime | None = Field(default=None, description="Publication date if known.")
    duration_seconds: int | None = Field(default=None, description="Duration for audio/video.")
    extraction_quality: ExtractionQuality
    media_refs: list[str] = Field(default_factory=list, description="Thumbnail / media URLs.")
    entity_hints: list[str] = Field(
        default_factory=list,
        description="Hashtags and concept tags to seed entity extraction.",
    )
    user_note: str | None = Field(default=None, description="User annotation from capture.")
    content_item_id: uuid.UUID = Field(description="FK to content_items — always required.")
    user_id: uuid.UUID = Field(description="Owner user ID — never omit.")
    needs_chunking: bool = Field(
        default=False,
        description="Set True by normaliser when document exceeds chunking threshold.",
    )

    @field_validator("title", mode="before")
    @classmethod
    def coerce_none_title(cls, v: object) -> str:
        """Convert None title to empty string — normaliser fills in the fallback."""
        return v if v is not None else ""

    @field_validator("raw_text", mode="before")
    @classmethod
    def coerce_none_text(cls, v: object) -> str:
        """Convert None raw_text to empty string for consistent downstream handling."""
        return v if v is not None else ""

    @property
    def word_count(self) -> int:
        """Approximate word count of raw_text. Used for chunking threshold check."""
        return len(self.raw_text.split()) if self.raw_text else 0

    @property
    def is_entity_seed(self) -> bool:
        """True for profile/entity documents — summarisation uses a different prompt."""
        return self.source_type in (
            "instagram_profile",
            "tiktok_profile",
            "linkedin_profile",
        )

    def __repr__(self) -> str:
        return (
            f"<CanonicalDocument source={self.source_type!r} "
            f"quality={self.extraction_quality!r} "
            f"words={self.word_count} "
            f"item={self.content_item_id}>"
        )
