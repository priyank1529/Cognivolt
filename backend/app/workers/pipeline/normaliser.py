"""
pipeline/normaliser.py — Canonical Document Builder & Normaliser (T7)
======================================================================
Validates and normalises the output of all extractors into a final
CanonicalDocument before it is passed to the AI pipeline agents.

Responsibilities:
  1. Text sanitisation — null bytes, control chars, excessive whitespace
  2. Truncation        — 50,000 character hard limit with [TRUNCATED] marker
  3. Title fallback    — URL domain if title is empty
  4. needs_chunking    — flag set when word count > 10,000
  5. DB persistence    — saves to content_item.extracted_data (JSONB)
  6. Status update     — sets content_item.status to "summarising"
  7. Validation        — rejects malformed documents with ValidationError

Usage:
    normaliser = DocumentNormaliser()
    doc = await normaliser.normalise(raw_doc)

    # Save to DB and update status
    await normaliser.save_to_db(doc, db_session, content_item_id)
"""

from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from urllib.parse import urlparse

from app.workers.pipeline.errors import ValidationError
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)

# Hard character limit for raw_text — prevents LLM context overflow
_MAX_TEXT_CHARS: int = 50_000

# Word count threshold above which chunked summarisation is used
_CHUNKING_THRESHOLD_WORDS: int = 10_000

# Text marker appended when truncation occurs
_TRUNCATED_MARKER: str = "\n\n[TRUNCATED]"


class DocumentNormaliser:
    """Normalises CanonicalDocuments before they enter the AI pipeline.

    All normalisations are non-destructive within the contract: we only
    clean up noise, never infer or hallucinate content.

    Args:
        max_text_chars:     Hard character limit (default 50,000).
        chunking_threshold: Word count for needs_chunking flag (default 10,000).
    """

    def __init__(
        self,
        max_text_chars: int = _MAX_TEXT_CHARS,
        chunking_threshold: int = _CHUNKING_THRESHOLD_WORDS,
    ) -> None:
        self.max_text_chars = max_text_chars
        self.chunking_threshold = chunking_threshold
        self.logger = logging.getLogger(__name__)

    def normalise(self, doc: CanonicalDocument) -> CanonicalDocument:
        """Apply all normalisation steps and return a clean CanonicalDocument.

        This is a pure function — the original doc is not mutated.
        Returns a new CanonicalDocument with all fields normalised.

        Steps applied (in order):
            1. Validate required fields (user_id, content_item_id)
            2. Sanitise raw_text (null bytes, control chars, whitespace)
            3. Truncate raw_text to max_text_chars
            4. Sanitise title; apply domain fallback if empty
            5. Set needs_chunking flag if word count > threshold

        Args:
            doc: Raw CanonicalDocument from an extractor.

        Returns:
            Normalised CanonicalDocument ready for AI pipeline.

        Raises:
            ValidationError: If required fields are missing or invalid.
        """
        self._validate(doc)

        # Step 2: Sanitise text
        clean_text = self._sanitise_text(doc.raw_text)

        # Step 3: Truncate
        if len(clean_text) > self.max_text_chars:
            self.logger.info(
                "Normaliser: truncating doc %s from %d to %d chars",
                doc.content_item_id, len(clean_text), self.max_text_chars,
            )
            clean_text = clean_text[:self.max_text_chars] + _TRUNCATED_MARKER

        # Step 4: Title normalisation
        clean_title = self._sanitise_title(doc.title, doc.url)

        # Step 5: Compute needs_chunking
        word_count = len(clean_text.split()) if clean_text else 0
        needs_chunking = word_count > self.chunking_threshold

        if needs_chunking:
            self.logger.info(
                "Normaliser: doc %s has %d words → needs_chunking=True",
                doc.content_item_id, word_count,
            )

        # Return a new model instance with normalised values
        return doc.model_copy(update={
            "raw_text": clean_text,
            "title": clean_title,
            "needs_chunking": needs_chunking,
        })

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def _validate(self, doc: CanonicalDocument) -> None:
        """Assert that all required fields are present and valid.

        Args:
            doc: The document to validate.

        Raises:
            ValidationError: On any field violation.
        """
        # These fields must always be present — they're injected by BaseExtractor
        if doc.content_item_id is None:
            raise ValidationError("CanonicalDocument.content_item_id is None")
        if doc.user_id is None:
            raise ValidationError("CanonicalDocument.user_id is None")

        # extraction_quality must be one of the allowed values
        allowed_quality = {"full", "partial", "metadata_only"}
        if doc.extraction_quality not in allowed_quality:
            raise ValidationError(
                f"Invalid extraction_quality: {doc.extraction_quality!r}. "
                f"Must be one of: {allowed_quality}"
            )

        # source_type must be set and non-empty
        if not doc.source_type:
            raise ValidationError("CanonicalDocument.source_type is empty")

    # ------------------------------------------------------------------
    # Text sanitisation
    # ------------------------------------------------------------------

    def _sanitise_text(self, text: str) -> str:
        """Remove null bytes, control characters, and collapse whitespace.

        Preserves:
          - Newlines (\n) — important for document structure
          - Tabs (\t) — preserve table alignment
          - All printable Unicode characters

        Removes:
          - Null bytes (\x00)
          - Other C0/C1 control characters
          - Runs of 3+ blank lines → maximum 2 consecutive newlines
          - Runs of 2+ spaces/tabs on a single line → single space

        Args:
            text: Raw text from an extractor.

        Returns:
            Clean text safe for storage and LLM processing.
        """
        if not text:
            return ""

        # Remove null bytes and control chars (keep \n and \t)
        cleaned = "".join(
            ch for ch in text
            if ch in ("\n", "\t") or not unicodedata.category(ch).startswith("C")
        )

        # Collapse 3+ consecutive blank lines to 2
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

        # Collapse inline multiple spaces/tabs to single space
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)

        return cleaned.strip()

    # ------------------------------------------------------------------
    # Title normalisation
    # ------------------------------------------------------------------

    def _sanitise_title(self, title: str, url: str | None) -> str:
        """Normalise the document title with domain fallback.

        Steps:
          1. Strip leading/trailing whitespace
          2. Remove null bytes and control characters
          3. Truncate to 512 characters
          4. If still empty, use the domain name from url
          5. If url is also None/empty, use "Untitled"

        Args:
            title: Raw title from the extractor.
            url:   Source URL (used as fallback).

        Returns:
            Normalised title string, never empty.
        """
        if title:
            # Remove control characters
            title = "".join(
                ch for ch in title
                if ch in (" ", "\t") or not unicodedata.category(ch).startswith("C")
            )
            title = title.strip()[:512]

        if not title:
            title = self._domain_fallback(url)

        return title

    def _domain_fallback(self, url: str | None) -> str:
        """Return the domain name from url, or "Untitled" as last resort.

        Args:
            url: Source URL string.

        Returns:
            Domain like "medium.com" or "Untitled".
        """
        if not url:
            return "Untitled"
        try:
            netloc = urlparse(url).netloc
            return netloc.lstrip("www.") or "Untitled"
        except Exception:
            return "Untitled"

    # ------------------------------------------------------------------
    # DB persistence helpers
    # ------------------------------------------------------------------

    async def save_to_db(
        self,
        doc: CanonicalDocument,
        session: "object",  # AsyncSession — avoid hard import
        content_item_id: uuid.UUID,
    ) -> None:
        """Persist the normalised document to content_items.extracted_data.

        Also updates:
          - content_items.extraction_quality
          - content_items.source_type
          - content_items.needs_chunking
          - content_items.status → "summarising"

        This uses a raw SQLAlchemy UPDATE for efficiency — we don't need
        to reload the full ORM object just to update these columns.

        Args:
            doc:             The normalised CanonicalDocument to persist.
            session:         Async SQLAlchemy session.
            content_item_id: The content_item PK to update.
        """
        from sqlalchemy import update

        from app.models.content import ContentItem

        values = {
            "extracted_data": doc.model_dump(
                mode="json",
                exclude={"content_item_id", "user_id"},  # store data only, not IDs
            ),
            "extraction_quality": doc.extraction_quality,
            "source_type": doc.source_type,
            "needs_chunking": doc.needs_chunking,
            "raw_text": doc.raw_text,
            "title": doc.title or None,
            "status": "summarising",
        }

        await session.execute(  # type: ignore[attr-defined]
            update(ContentItem)
            .where(ContentItem.id == content_item_id)
            .values(**values)
        )
        await session.commit()  # type: ignore[attr-defined]

        self.logger.info(
            "Normaliser: saved doc %s to DB (quality=%s, words=%d)",
            content_item_id, doc.extraction_quality, doc.word_count,
        )

    async def mark_failed(
        self,
        session: "object",
        content_item_id: uuid.UUID,
        error_message: str,
    ) -> None:
        """Mark a content_item as failed with a human-readable error message.

        Called by the Celery error handler when all retries are exhausted.

        Args:
            session:         Async SQLAlchemy session.
            content_item_id: The content_item PK to update.
            error_message:   User-readable description of what went wrong.
        """
        from sqlalchemy import update

        from app.models.content import ContentItem

        await session.execute(  # type: ignore[attr-defined]
            update(ContentItem)
            .where(ContentItem.id == content_item_id)
            .values(status="failed", error_message=error_message[:1000])
        )
        await session.commit()  # type: ignore[attr-defined]
        self.logger.warning(
            "Normaliser: marked content_item %s as failed: %s",
            content_item_id, error_message[:100],
        )
