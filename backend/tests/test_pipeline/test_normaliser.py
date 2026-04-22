"""
tests/test_pipeline/test_normaliser.py — DocumentNormaliser Tests (T7)
=======================================================================
Tests text sanitisation, truncation, title fallback, word count,
and needs_chunking flag logic.
"""

import uuid

import pytest

from app.workers.pipeline.errors import ValidationError
from app.workers.pipeline.normaliser import DocumentNormaliser, _MAX_TEXT_CHARS
from app.workers.pipeline.schemas import CanonicalDocument


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def make_doc(**kwargs: object) -> CanonicalDocument:
    """Build a minimal valid CanonicalDocument for testing."""
    defaults = {
        "source_type": "web_article",
        "extraction_quality": "full",
        "raw_text": "Some content here.",
        "title": "Test Article",
        "content_item_id": uuid.uuid4(),
        "user_id": uuid.uuid4(),
    }
    defaults.update(kwargs)
    return CanonicalDocument(**defaults)  # type: ignore[arg-type]


@pytest.fixture()
def normaliser() -> DocumentNormaliser:
    return DocumentNormaliser()


# ---------------------------------------------------------------------------
# Text sanitisation
# ---------------------------------------------------------------------------

class TestTextSanitisation:
    def test_removes_null_bytes(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(raw_text="Hello\x00World")
        result = normaliser.normalise(doc)
        assert "\x00" not in result.raw_text
        assert "HelloWorld" in result.raw_text

    def test_collapses_excessive_blank_lines(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(raw_text="Line 1\n\n\n\n\nLine 2")
        result = normaliser.normalise(doc)
        # 3+ newlines should become exactly 2
        assert "\n\n\n" not in result.raw_text

    def test_collapses_excessive_spaces(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(raw_text="word   word")
        result = normaliser.normalise(doc)
        assert "   " not in result.raw_text

    def test_preserves_single_newlines(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(raw_text="Line 1\nLine 2")
        result = normaliser.normalise(doc)
        assert "Line 1\nLine 2" in result.raw_text

    def test_strips_leading_trailing_whitespace(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(raw_text="  \n  Hello World  \n  ")
        result = normaliser.normalise(doc)
        assert result.raw_text == "Hello World"

    def test_removes_control_chars(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(raw_text="Hello\x01\x02\x03World")
        result = normaliser.normalise(doc)
        assert "\x01" not in result.raw_text
        assert "\x02" not in result.raw_text


# ---------------------------------------------------------------------------
# Truncation
# ---------------------------------------------------------------------------

class TestTruncation:
    def test_short_text_not_truncated(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(raw_text="Short text")
        result = normaliser.normalise(doc)
        assert "[TRUNCATED]" not in result.raw_text

    def test_long_text_truncated(self) -> None:
        normaliser = DocumentNormaliser(max_text_chars=100)
        long_text = "a" * 200
        doc = make_doc(raw_text=long_text)
        result = normaliser.normalise(doc)
        assert result.raw_text.endswith("[TRUNCATED]")
        assert len(result.raw_text) <= 100 + len("\n\n[TRUNCATED]")

    def test_truncation_at_exact_limit(self) -> None:
        normaliser = DocumentNormaliser(max_text_chars=50)
        exact_text = "x" * 50
        doc = make_doc(raw_text=exact_text)
        result = normaliser.normalise(doc)
        assert "[TRUNCATED]" not in result.raw_text

    def test_truncation_at_limit_plus_one(self) -> None:
        normaliser = DocumentNormaliser(max_text_chars=50)
        doc = make_doc(raw_text="x" * 51)
        result = normaliser.normalise(doc)
        assert "[TRUNCATED]" in result.raw_text


# ---------------------------------------------------------------------------
# Title normalisation and fallbacks
# ---------------------------------------------------------------------------

class TestTitleNormalisation:
    def test_normal_title_preserved(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(title="My Article Title")
        result = normaliser.normalise(doc)
        assert result.title == "My Article Title"

    def test_empty_title_falls_back_to_domain(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(title="", url="https://medium.com/some/article")
        result = normaliser.normalise(doc)
        assert result.title == "medium.com"

    def test_none_title_falls_back_to_domain(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(title="", url="https://www.example.com/page")
        result = normaliser.normalise(doc)
        assert result.title == "example.com"  # www. stripped

    def test_no_url_no_title_becomes_untitled(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(title="", url=None)
        result = normaliser.normalise(doc)
        assert result.title == "Untitled"

    def test_title_truncated_to_512_chars(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(title="T" * 600)
        result = normaliser.normalise(doc)
        assert len(result.title) <= 512


# ---------------------------------------------------------------------------
# needs_chunking flag
# ---------------------------------------------------------------------------

class TestNeedsChunking:
    def test_short_doc_no_chunking(self) -> None:
        normaliser = DocumentNormaliser(chunking_threshold=100)
        doc = make_doc(raw_text="short text")
        result = normaliser.normalise(doc)
        assert result.needs_chunking is False

    def test_long_doc_needs_chunking(self) -> None:
        normaliser = DocumentNormaliser(chunking_threshold=5)
        doc = make_doc(raw_text="one two three four five six seven eight")
        result = normaliser.normalise(doc)
        assert result.needs_chunking is True

    def test_exactly_at_threshold_no_chunking(self) -> None:
        normaliser = DocumentNormaliser(chunking_threshold=3)
        doc = make_doc(raw_text="one two three")
        result = normaliser.normalise(doc)
        # 3 words at threshold of 3 → should NOT need chunking (> not >=)
        assert result.needs_chunking is False

    def test_empty_text_no_chunking(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(raw_text="", extraction_quality="metadata_only")
        result = normaliser.normalise(doc)
        assert result.needs_chunking is False


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

class TestValidation:
    def test_valid_doc_passes(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc()
        result = normaliser.normalise(doc)  # Should not raise
        assert result is not None

    def test_invalid_extraction_quality_raises(self, normaliser: DocumentNormaliser) -> None:
        # We bypass Pydantic validation to test normaliser's own check
        doc = make_doc()
        object.__setattr__(doc, "extraction_quality", "unknown_value")
        with pytest.raises(ValidationError):
            normaliser.normalise(doc)

    def test_metadata_only_passes_with_empty_text(self, normaliser: DocumentNormaliser) -> None:
        doc = make_doc(raw_text="", extraction_quality="metadata_only")
        result = normaliser.normalise(doc)
        assert result.extraction_quality == "metadata_only"

    def test_normalise_does_not_mutate_original(self, normaliser: DocumentNormaliser) -> None:
        original_text = "  dirty text  "
        doc = make_doc(raw_text=original_text)
        normaliser.normalise(doc)
        # Original document should be unchanged
        assert doc.raw_text == original_text
