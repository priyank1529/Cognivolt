"""
tests/test_pipeline/test_web_extractor.py — WebExtractor Unit Tests
====================================================================
Tests the 5-step degradation chain in WebExtractor, plus the HTML parsing
helpers. All network calls (curl_cffi, patchright, Crawl4AI, Wayback) are
mocked — no real HTTP requests are made.

Test classes:
    TestExtractTextFromHtml       — trafilatura + fallback logic
    TestExtractTitleFromHtml      — og:title vs <title> preference
    TestExtractWithCurlCffi       — Step 1 success/failure/paywall paths
    TestExtractWithPatchright     — Step 2 success/failure/paywall paths
    TestWaybackThenMetadata       — Steps 4+5 tail behaviour
    TestExtractChain              — Full 5-step orchestration
"""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.workers.pipeline.errors import ExtractionError, PaywallError
from app.workers.pipeline.extractors.web import WebExtractor
from app.workers.pipeline.schemas import CanonicalDocument


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def extractor() -> WebExtractor:
    return WebExtractor(
        content_item_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        timeout_seconds=10.0,
    )


def _make_doc(quality: str = "full") -> CanonicalDocument:
    """Build a minimal CanonicalDocument for use as a mock return value."""
    return CanonicalDocument(
        source_type="web_article",
        raw_text="article content " * 20,
        title="Test Article",
        author=None,
        url="https://example.com/article",
        published_at=None,
        duration_seconds=None,
        extraction_quality=quality,  # type: ignore[arg-type]
        media_refs=[],
        entity_hints=[],
        user_note=None,
        content_item_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        needs_chunking=False,
    )


_LONG_HTML = """
<html>
<head>
  <title>Test Article</title>
  <meta property="og:title" content="OG Test Article" />
</head>
<body>
  <article>
    <p>{body}</p>
  </article>
</body>
</html>
""".format(body="This is the article body text. " * 30)

_SHORT_HTML = "<html><body><p>Short.</p></body></html>"

_PAYWALL_HTML = """
<html><body>
<p>Subscribe to continue reading this article.</p>
</body></html>
"""


# ---------------------------------------------------------------------------
# TestExtractTextFromHtml
# ---------------------------------------------------------------------------

class TestExtractTextFromHtml:
    def test_returns_article_body_from_trafilatura(self, extractor: WebExtractor) -> None:
        with patch("trafilatura.extract", return_value="clean article text"):
            result = extractor._extract_text_from_html("<html><body>x</body></html>")
        assert result == "clean article text"

    def test_falls_back_to_regex_when_trafilatura_returns_none(
        self, extractor: WebExtractor
    ) -> None:
        with patch("trafilatura.extract", return_value=None):
            result = extractor._extract_text_from_html("<p>hello world</p>")
        assert "hello world" in result
        assert "<p>" not in result

    def test_falls_back_to_regex_when_trafilatura_raises(
        self, extractor: WebExtractor
    ) -> None:
        with patch("trafilatura.extract", side_effect=Exception("boom")):
            result = extractor._extract_text_from_html("<p>fallback text</p>")
        assert "fallback text" in result
        assert "<p>" not in result


# ---------------------------------------------------------------------------
# TestExtractTitleFromHtml
# ---------------------------------------------------------------------------

class TestExtractTitleFromHtml:
    def test_prefers_og_title_over_title_tag(self, extractor: WebExtractor) -> None:
        html = (
            '<head>'
            '<title>Plain Title</title>'
            '<meta property="og:title" content="OG Title" />'
            '</head>'
        )
        assert extractor._extract_title_from_html(html) == "OG Title"

    def test_falls_back_to_title_tag(self, extractor: WebExtractor) -> None:
        html = "<head><title>Plain Title</title></head>"
        assert extractor._extract_title_from_html(html) == "Plain Title"

    def test_returns_empty_string_when_no_title(self, extractor: WebExtractor) -> None:
        assert extractor._extract_title_from_html("<html><body>no title</body></html>") == ""


# ---------------------------------------------------------------------------
# TestExtractWithCurlCffi
# ---------------------------------------------------------------------------

class TestExtractWithCurlCffi:
    def _mock_curl_response(self, html: str, status: int = 200) -> MagicMock:
        resp = MagicMock()
        resp.text = html
        resp.raise_for_status = MagicMock()
        return resp

    @pytest.mark.asyncio
    async def test_success_returns_canonical_document(
        self, extractor: WebExtractor
    ) -> None:
        mock_resp = self._mock_curl_response(_LONG_HTML)
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_session.get = AsyncMock(return_value=mock_resp)

        with patch("curl_cffi.requests.AsyncSession", return_value=mock_session), \
             patch("trafilatura.extract", return_value="article body " * 20):
            doc = await extractor._extract_with_curl_cffi("https://example.com")

        assert doc is not None
        assert doc.extraction_quality == "full"
        assert doc.raw_text != ""

    @pytest.mark.asyncio
    async def test_returns_none_when_content_too_short(
        self, extractor: WebExtractor
    ) -> None:
        mock_resp = self._mock_curl_response(_SHORT_HTML)
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_session.get = AsyncMock(return_value=mock_resp)

        with patch("curl_cffi.requests.AsyncSession", return_value=mock_session), \
             patch("trafilatura.extract", return_value="tiny"):
            doc = await extractor._extract_with_curl_cffi("https://example.com")

        assert doc is None

    @pytest.mark.asyncio
    async def test_raises_paywall_error_on_hard_paywall(
        self, extractor: WebExtractor
    ) -> None:
        mock_resp = self._mock_curl_response(_PAYWALL_HTML)
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_session.get = AsyncMock(return_value=mock_resp)

        # Must be > _MIN_CONTENT_LENGTH (200) so we don't return None first,
        # but < _PAYWALL_CHECK_MAX_LENGTH (2000) so the paywall check fires.
        paywall_text = "Subscribe to continue reading this exclusive article. " * 5
        with patch("curl_cffi.requests.AsyncSession", return_value=mock_session), \
             patch("trafilatura.extract", return_value=paywall_text):
            with pytest.raises(PaywallError):
                await extractor._extract_with_curl_cffi("https://example.com")

    @pytest.mark.asyncio
    async def test_no_paywall_false_positive_on_long_content(
        self, extractor: WebExtractor
    ) -> None:
        # Long article that happens to mention "subscribe to read" in the footer
        long_body = ("Real article content. " * 100) + " subscribe to read more."
        mock_resp = self._mock_curl_response(_LONG_HTML)
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_session.get = AsyncMock(return_value=mock_resp)

        with patch("curl_cffi.requests.AsyncSession", return_value=mock_session), \
             patch("trafilatura.extract", return_value=long_body):
            doc = await extractor._extract_with_curl_cffi("https://example.com")

        # Should NOT raise PaywallError — content is too long to be a paywall stub
        assert doc is not None
        assert doc.extraction_quality == "full"

    @pytest.mark.asyncio
    async def test_raises_extraction_error_on_fetch_failure(
        self, extractor: WebExtractor
    ) -> None:
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_session.get = AsyncMock(side_effect=Exception("connection refused"))

        with patch("curl_cffi.requests.AsyncSession", return_value=mock_session):
            with pytest.raises(ExtractionError, match="curl_cffi failed"):
                await extractor._extract_with_curl_cffi("https://example.com")


# ---------------------------------------------------------------------------
# TestExtractWithPatchright
# ---------------------------------------------------------------------------

class TestExtractWithPatchright:
    def _mock_patchright(self, html: str) -> MagicMock:
        """Build a minimal patchright mock hierarchy."""
        page = AsyncMock()
        page.goto = AsyncMock()
        page.content = AsyncMock(return_value=html)

        context = AsyncMock()
        context.new_page = AsyncMock(return_value=page)

        browser = AsyncMock()
        browser.new_context = AsyncMock(return_value=context)
        browser.close = AsyncMock()

        chromium = AsyncMock()
        chromium.launch = AsyncMock(return_value=browser)

        playwright_instance = MagicMock()
        playwright_instance.chromium = chromium

        cm = AsyncMock()
        cm.__aenter__ = AsyncMock(return_value=playwright_instance)
        cm.__aexit__ = AsyncMock(return_value=False)
        return cm

    @pytest.mark.asyncio
    async def test_success_returns_canonical_document(
        self, extractor: WebExtractor
    ) -> None:
        mock_pw = self._mock_patchright(_LONG_HTML)
        with patch("patchright.async_api.async_playwright", return_value=mock_pw), \
             patch("trafilatura.extract", return_value="article body " * 20):
            doc = await extractor._extract_with_patchright("https://example.com")

        assert doc is not None
        assert doc.extraction_quality == "full"

    @pytest.mark.asyncio
    async def test_returns_none_when_content_too_short(
        self, extractor: WebExtractor
    ) -> None:
        mock_pw = self._mock_patchright(_SHORT_HTML)
        with patch("patchright.async_api.async_playwright", return_value=mock_pw), \
             patch("trafilatura.extract", return_value="tiny"):
            doc = await extractor._extract_with_patchright("https://example.com")

        assert doc is None

    @pytest.mark.asyncio
    async def test_raises_paywall_error_on_hard_paywall(
        self, extractor: WebExtractor
    ) -> None:
        mock_pw = self._mock_patchright(_PAYWALL_HTML)
        paywall_text = "Subscribe to continue reading this exclusive article. " * 5
        with patch("patchright.async_api.async_playwright", return_value=mock_pw), \
             patch("trafilatura.extract", return_value=paywall_text):
            with pytest.raises(PaywallError):
                await extractor._extract_with_patchright("https://example.com")

    @pytest.mark.asyncio
    async def test_raises_extraction_error_on_browser_failure(
        self, extractor: WebExtractor
    ) -> None:
        mock_pw = AsyncMock()
        mock_pw.__aenter__ = AsyncMock(side_effect=Exception("browser crash"))
        mock_pw.__aexit__ = AsyncMock(return_value=False)

        with patch("patchright.async_api.async_playwright", return_value=mock_pw):
            with pytest.raises(ExtractionError, match="patchright failed"):
                await extractor._extract_with_patchright("https://example.com")


# ---------------------------------------------------------------------------
# TestWaybackThenMetadata
# ---------------------------------------------------------------------------

class TestWaybackThenMetadata:
    @pytest.mark.asyncio
    async def test_uses_wayback_snapshot_when_available(
        self, extractor: WebExtractor
    ) -> None:
        partial_doc = _make_doc(quality="partial")
        with patch.object(
            extractor, "_get_wayback_url", AsyncMock(return_value="https://web.archive.org/web/2024/https://example.com")
        ), patch.object(
            extractor, "_extract_with_crawl4ai", AsyncMock(return_value=partial_doc)
        ):
            doc = await extractor._wayback_then_metadata("https://example.com")

        assert doc.extraction_quality == "partial"

    @pytest.mark.asyncio
    async def test_falls_back_to_metadata_only_when_no_snapshot(
        self, extractor: WebExtractor
    ) -> None:
        with patch.object(extractor, "_get_wayback_url", AsyncMock(return_value=None)):
            doc = await extractor._wayback_then_metadata("https://example.com")

        assert doc.extraction_quality == "metadata_only"

    @pytest.mark.asyncio
    async def test_falls_back_to_metadata_only_when_wayback_raises(
        self, extractor: WebExtractor
    ) -> None:
        with patch.object(
            extractor, "_get_wayback_url", AsyncMock(side_effect=Exception("timeout"))
        ):
            doc = await extractor._wayback_then_metadata("https://example.com")

        assert doc.extraction_quality == "metadata_only"


# ---------------------------------------------------------------------------
# TestExtractChain — full 5-step orchestration
# ---------------------------------------------------------------------------

class TestExtractChain:
    @pytest.mark.asyncio
    async def test_returns_on_curl_cffi_success(self, extractor: WebExtractor) -> None:
        """Step 1 succeeds — Steps 2–5 must never be called."""
        full_doc = _make_doc("full")
        with patch.object(extractor, "_extract_with_curl_cffi", AsyncMock(return_value=full_doc)) as mock_step1, \
             patch.object(extractor, "_extract_with_patchright", AsyncMock()) as mock_step2, \
             patch.object(extractor, "_extract_with_crawl4ai", AsyncMock()) as mock_step3, \
             patch.object(extractor, "_wayback_then_metadata", AsyncMock()) as mock_tail:
            doc = await extractor.extract("https://example.com")

        assert doc.extraction_quality == "full"
        mock_step1.assert_called_once()
        mock_step2.assert_not_called()
        mock_step3.assert_not_called()
        mock_tail.assert_not_called()

    @pytest.mark.asyncio
    async def test_falls_through_to_patchright_when_curl_returns_none(
        self, extractor: WebExtractor
    ) -> None:
        full_doc = _make_doc("full")
        with patch.object(extractor, "_extract_with_curl_cffi", AsyncMock(return_value=None)), \
             patch.object(extractor, "_extract_with_patchright", AsyncMock(return_value=full_doc)) as mock_step2, \
             patch.object(extractor, "_extract_with_crawl4ai", AsyncMock()) as mock_step3:
            doc = await extractor.extract("https://example.com")

        assert doc.extraction_quality == "full"
        mock_step2.assert_called_once()
        mock_step3.assert_not_called()

    @pytest.mark.asyncio
    async def test_falls_through_to_crawl4ai_when_scrapling_steps_return_none(
        self, extractor: WebExtractor
    ) -> None:
        full_doc = _make_doc("full")
        with patch.object(extractor, "_extract_with_curl_cffi", AsyncMock(return_value=None)), \
             patch.object(extractor, "_extract_with_patchright", AsyncMock(return_value=None)), \
             patch.object(extractor, "_extract_with_crawl4ai", AsyncMock(return_value=full_doc)) as mock_step3:
            doc = await extractor.extract("https://example.com")

        assert doc.extraction_quality == "full"
        mock_step3.assert_called_once()

    @pytest.mark.asyncio
    async def test_curl_cffi_paywall_jumps_to_wayback(
        self, extractor: WebExtractor
    ) -> None:
        """PaywallError from Step 1 must skip Steps 2+3 and go straight to Wayback."""
        wayback_doc = _make_doc("metadata_only")
        with patch.object(
            extractor, "_extract_with_curl_cffi",
            AsyncMock(side_effect=PaywallError("paywall", url="https://example.com"))
        ), \
             patch.object(extractor, "_extract_with_patchright", AsyncMock()) as mock_step2, \
             patch.object(extractor, "_extract_with_crawl4ai", AsyncMock()) as mock_step3, \
             patch.object(extractor, "_wayback_then_metadata", AsyncMock(return_value=wayback_doc)) as mock_tail:
            await extractor.extract("https://example.com")

        mock_step2.assert_not_called()
        mock_step3.assert_not_called()
        mock_tail.assert_called_once_with("https://example.com")

    @pytest.mark.asyncio
    async def test_patchright_paywall_jumps_to_wayback(
        self, extractor: WebExtractor
    ) -> None:
        """PaywallError from Step 2 must skip Step 3 and go straight to Wayback."""
        wayback_doc = _make_doc("metadata_only")
        with patch.object(extractor, "_extract_with_curl_cffi", AsyncMock(return_value=None)), \
             patch.object(
                 extractor, "_extract_with_patchright",
                 AsyncMock(side_effect=PaywallError("paywall", url="https://example.com"))
             ), \
             patch.object(extractor, "_extract_with_crawl4ai", AsyncMock()) as mock_step3, \
             patch.object(extractor, "_wayback_then_metadata", AsyncMock(return_value=wayback_doc)) as mock_tail:
            await extractor.extract("https://example.com")

        mock_step3.assert_not_called()
        mock_tail.assert_called_once_with("https://example.com")

    @pytest.mark.asyncio
    async def test_crawl4ai_paywall_jumps_to_wayback(
        self, extractor: WebExtractor
    ) -> None:
        wayback_doc = _make_doc("metadata_only")
        with patch.object(extractor, "_extract_with_curl_cffi", AsyncMock(return_value=None)), \
             patch.object(extractor, "_extract_with_patchright", AsyncMock(return_value=None)), \
             patch.object(
                 extractor, "_extract_with_crawl4ai",
                 AsyncMock(side_effect=PaywallError("paywall", url="https://example.com"))
             ), \
             patch.object(extractor, "_wayback_then_metadata", AsyncMock(return_value=wayback_doc)) as mock_tail:
            await extractor.extract("https://example.com")

        mock_tail.assert_called_once_with("https://example.com")

    @pytest.mark.asyncio
    async def test_all_extractors_fail_falls_back_to_metadata(
        self, extractor: WebExtractor
    ) -> None:
        """All 3 extractors raise ExtractionError — must end at metadata_only."""
        with patch.object(
            extractor, "_extract_with_curl_cffi",
            AsyncMock(side_effect=ExtractionError("fail"))
        ), \
             patch.object(
                 extractor, "_extract_with_patchright",
                 AsyncMock(side_effect=ExtractionError("fail"))
             ), \
             patch.object(
                 extractor, "_extract_with_crawl4ai",
                 AsyncMock(side_effect=ExtractionError("fail"))
             ), \
             patch.object(extractor, "_get_wayback_url", AsyncMock(return_value=None)):
            doc = await extractor.extract("https://example.com")

        assert doc.extraction_quality == "metadata_only"

    @pytest.mark.asyncio
    async def test_extraction_error_does_not_short_circuit(
        self, extractor: WebExtractor
    ) -> None:
        """ExtractionError (not PaywallError) must continue to the next step."""
        full_doc = _make_doc("full")
        with patch.object(
            extractor, "_extract_with_curl_cffi",
            AsyncMock(side_effect=ExtractionError("network timeout"))
        ), \
             patch.object(
                 extractor, "_extract_with_patchright",
                 AsyncMock(return_value=full_doc)
             ) as mock_step2:
            doc = await extractor.extract("https://example.com")

        # Step 2 must still be attempted after Step 1's ExtractionError
        mock_step2.assert_called_once()
        assert doc.extraction_quality == "full"
