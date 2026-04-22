"""
tests/test_pipeline/test_schemas.py — CanonicalDocument Schema Tests
====================================================================
Tests schema construction, validators, computed properties, and
the entity_seed detection logic.
"""

import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.workers.pipeline.schemas import CanonicalDocument


def make_doc(**kwargs: object) -> CanonicalDocument:
    defaults = {
        "source_type": "web_article",
        "extraction_quality": "full",
        "content_item_id": uuid.uuid4(),
        "user_id": uuid.uuid4(),
    }
    defaults.update(kwargs)
    return CanonicalDocument(**defaults)  # type: ignore[arg-type]


class TestCanonicalDocumentConstruction:
    def test_minimal_valid_document(self) -> None:
        doc = make_doc()
        assert doc.source_type == "web_article"
        assert doc.extraction_quality == "full"
        assert doc.raw_text == ""
        assert doc.title == ""

    def test_none_title_coerced_to_empty_string(self) -> None:
        doc = make_doc(title=None)
        assert doc.title == ""

    def test_none_raw_text_coerced_to_empty_string(self) -> None:
        doc = make_doc(raw_text=None)
        assert doc.raw_text == ""

    def test_full_document_construction(self) -> None:
        now = datetime.now(tz=timezone.utc)
        doc = CanonicalDocument(
            source_type="youtube",
            extraction_quality="full",
            raw_text="Full transcript here.",
            title="My YouTube Video",
            author="channel_name",
            url="https://youtube.com/watch?v=abc",
            published_at=now,
            duration_seconds=300,
            media_refs=["https://thumbnail.url"],
            entity_hints=["AI", "machine learning"],
            user_note="Interesting video",
            content_item_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
        )
        assert doc.author == "channel_name"
        assert doc.duration_seconds == 300
        assert doc.needs_chunking is False

    def test_invalid_source_type_raises(self) -> None:
        with pytest.raises(PydanticValidationError):
            make_doc(source_type="invalid_source")

    def test_invalid_extraction_quality_raises(self) -> None:
        with pytest.raises(PydanticValidationError):
            make_doc(extraction_quality="unknown")


class TestWordCount:
    def test_empty_text_word_count_zero(self) -> None:
        doc = make_doc(raw_text="")
        assert doc.word_count == 0

    def test_single_word(self) -> None:
        doc = make_doc(raw_text="hello")
        assert doc.word_count == 1

    def test_multiple_words(self) -> None:
        doc = make_doc(raw_text="the quick brown fox")
        assert doc.word_count == 4

    def test_word_count_with_newlines(self) -> None:
        doc = make_doc(raw_text="line one\nline two\nline three")
        assert doc.word_count == 6


class TestIsEntitySeed:
    def test_instagram_profile_is_entity_seed(self) -> None:
        doc = make_doc(source_type="instagram_profile")
        assert doc.is_entity_seed is True

    def test_tiktok_profile_is_entity_seed(self) -> None:
        doc = make_doc(source_type="tiktok_profile")
        assert doc.is_entity_seed is True

    def test_linkedin_profile_is_entity_seed(self) -> None:
        doc = make_doc(source_type="linkedin_profile")
        assert doc.is_entity_seed is True

    def test_web_article_not_entity_seed(self) -> None:
        doc = make_doc(source_type="web_article")
        assert doc.is_entity_seed is False

    def test_youtube_not_entity_seed(self) -> None:
        doc = make_doc(source_type="youtube")
        assert doc.is_entity_seed is False

    def test_instagram_reel_not_entity_seed(self) -> None:
        doc = make_doc(source_type="instagram_reel")
        assert doc.is_entity_seed is False


class TestRepr:
    def test_repr_contains_source_type(self) -> None:
        doc = make_doc(source_type="youtube")
        assert "youtube" in repr(doc)

    def test_repr_contains_quality(self) -> None:
        doc = make_doc(extraction_quality="partial")
        assert "partial" in repr(doc)
