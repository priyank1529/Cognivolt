"""
extractors/web.py — Web Page / Article Extractor
=================================================
Extracts full readable text from any generic web URL. Implements a 5-step
degradation chain, escalating to heavier (but more capable) tools only when
lighter ones fail or detect a paywall:

    Step 1: curl_cffi HTTP + Chrome TLS fingerprint (fast, no browser)
       └─ Success                    → extraction_quality: "full"
       └─ Content < 200 chars        → Step 2
       └─ PaywallError               → _wayback_then_metadata (skip Steps 2–3)

    Step 2: patchright stealth browser (JS rendering + anti-bot patches)
       └─ Success                    → extraction_quality: "full"
       └─ Content < 200 chars        → Step 3
       └─ PaywallError               → _wayback_then_metadata (skip Step 3)

    Step 3: Crawl4AI headless extraction (battle-tested fallback)
       └─ Success                    → extraction_quality: "full"
       └─ Content < 200 chars        → _wayback_then_metadata
       └─ PaywallError               → _wayback_then_metadata

    Step 4: Wayback Machine archive fallback
       └─ Snapshot found + extracted → extraction_quality: "partial"
       └─ No snapshot / failure      → Step 5

    Step 5: Metadata-only fallback
       └─ Always succeeds            → extraction_quality: "metadata_only"

PaywallError routing: when any of Steps 1–3 raises PaywallError, the
remaining extraction steps are skipped. There is no point retrying with
a different extractor on a hard paywall — jump straight to Wayback.

Class hierarchy:
    BaseExtractor
    └── WebExtractor
"""

from __future__ import annotations

import logging
import re
from urllib.parse import urlparse

import httpx

from app.workers.pipeline.errors import ExtractionError, PaywallError
from app.workers.pipeline.extractors.base import BaseExtractor
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)

# Minimum character count to consider extraction successful
_MIN_CONTENT_LENGTH = 200

# Only check for paywall markers when content is below this length.
# Pages with more text than this were clearly accessible despite any
# subscription prompts in the page chrome (Substack, Medium, etc.).
_PAYWALL_CHECK_MAX_LENGTH = 2_000

# Patchright browser navigation timeout in milliseconds.
# curl_cffi uses self._http_timeout in seconds — different unit, see method.
_PATCHRIGHT_TIMEOUT_MS: int = 15_000

# Known hard paywall DOM indicators (CSS selectors as text markers)
_PAYWALL_MARKERS = [
    "subscribeto read",
    "subscribe to continue",
    "members only",
    "sign in to read",
    "premium content",
    "unlock this article",
    "paywall",
    "purchase a subscription",
]


class WebExtractor(BaseExtractor):
    """Extracts content from generic web articles and pages.

    Implements a 5-step degradation chain: curl_cffi (TLS impersonation) →
    patchright (stealth browser) → Crawl4AI → Wayback Machine → metadata-only.

    Args:
        content_item_id: FK to content_items table.
        user_id:         Owner's user ID (user-scoping rule).
        timeout_seconds: Hard extraction timeout per attempt (default 15s).
    """

    def __init__(
        self,
        content_item_id: "import uuid; uuid.UUID",
        user_id: "import uuid; uuid.UUID",
        timeout_seconds: float = 15.0,
    ) -> None:
        super().__init__(content_item_id, user_id)
        self._http_timeout = timeout_seconds

    async def extract(self, url: str) -> CanonicalDocument:
        """Extract content from a web URL using the 5-step degradation chain.

        Args:
            url: The web page URL to extract.

        Returns:
            CanonicalDocument with extraction_quality set to "full", "partial",
            or "metadata_only" depending on how far down the chain we fell.
        """
        self.logger.info("WebExtractor: starting extraction for %s", url)

        # Step 1: curl_cffi — fast HTTP with Chrome TLS fingerprint
        try:
            doc = await self._run_with_timeout(
                self._extract_with_curl_cffi(url),
                timeout_seconds=self._http_timeout,
                description="curl_cffi extraction",
            )
            if doc is not None:
                return doc  # type: ignore[return-value]
        except PaywallError:
            self.logger.info("curl_cffi: paywall at %s → Wayback", url)
            return await self._wayback_then_metadata(url)
        except ExtractionError as exc:
            self.logger.warning("curl_cffi failed for %s: %s", url, exc)

        # Step 2: patchright — stealth browser with anti-detection patches
        try:
            doc = await self._run_with_timeout(
                self._extract_with_patchright(url),
                timeout_seconds=self._http_timeout,
                description="patchright extraction",
            )
            if doc is not None:
                return doc  # type: ignore[return-value]
        except PaywallError:
            self.logger.info("patchright: paywall at %s → Wayback", url)
            return await self._wayback_then_metadata(url)
        except ExtractionError as exc:
            self.logger.warning("patchright failed for %s: %s", url, exc)

        # Step 3: Crawl4AI — battle-tested headless fallback
        try:
            doc = await self._run_with_timeout(
                self._extract_with_crawl4ai(url),
                timeout_seconds=self._http_timeout,
                description="Crawl4AI extraction",
            )
            if doc is not None:
                return doc  # type: ignore[return-value]
        except PaywallError:
            self.logger.info("Crawl4AI: paywall at %s → Wayback", url)
            return await self._wayback_then_metadata(url)
        except ExtractionError as exc:
            self.logger.warning("Crawl4AI failed for %s: %s", url, exc)

        return await self._wayback_then_metadata(url)

    # ------------------------------------------------------------------
    # Step 1: curl_cffi — TLS fingerprint impersonation
    # ------------------------------------------------------------------

    async def _extract_with_curl_cffi(self, url: str) -> CanonicalDocument | None:
        """Fetch a URL using curl_cffi with browser TLS fingerprint impersonation.

        curl_cffi sends the exact TLS Client Hello of a real browser (Chrome by
        default), defeating JA3-based bot detection used by Cloudflare and
        similar services. No browser is launched — this is pure HTTP, so it is
        significantly faster than any browser-based step.

        Args:
            url: The URL to fetch.

        Returns:
            CanonicalDocument on success, None if content is too short.

        Raises:
            PaywallError:    If paywall markers are detected in short content.
            ExtractionError: If the request fails.
        """
        try:
            from curl_cffi.requests import AsyncSession  # lazy import
        except ImportError:
            raise ExtractionError(
                "curl_cffi is not installed. Run: uv add curl-cffi"
            )

        try:
            async with AsyncSession() as session:
                response = await session.get(
                    url,
                    impersonate="chrome131",
                    timeout=self._http_timeout,
                    allow_redirects=True,
                )
                response.raise_for_status()
                html = response.text
        except Exception as exc:
            raise ExtractionError(
                f"curl_cffi failed for {url}: {exc}", url=url
            ) from exc

        raw_text = self._sanitize_text(self._extract_text_from_html(html, url))

        if len(raw_text) < _MIN_CONTENT_LENGTH:
            return None

        if len(raw_text) < _PAYWALL_CHECK_MAX_LENGTH and self._is_paywall(raw_text):
            raise PaywallError(f"Hard paywall detected at {url}", url=url)

        return self._build_canonical(
            source_type="web_article",
            extraction_quality="full",
            raw_text=raw_text,
            title=self._extract_title_from_html(html),
            url=url,
        )

    # ------------------------------------------------------------------
    # Step 2: patchright — stealth browser
    # ------------------------------------------------------------------

    async def _extract_with_patchright(self, url: str) -> CanonicalDocument | None:
        """Fetch a URL using patchright (patched Playwright) with stealth patches.

        patchright patches 40+ automation detection signals (navigator.webdriver,
        chrome.runtime, etc.) that sites use to identify headless browsers.
        Used as a fallback when curl_cffi's HTTP approach cannot get the content
        (e.g. heavy SPA pages that require JS execution to render the article).

        Args:
            url: The URL to fetch.

        Returns:
            CanonicalDocument on success, None if content is too short.

        Raises:
            PaywallError:    If paywall markers are detected in short content.
            ExtractionError: If patchright fails to navigate or render.
        """
        try:
            from patchright.async_api import async_playwright  # lazy import
        except ImportError:
            raise ExtractionError(
                "patchright is not installed. Run: uv add patchright"
            )

        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                try:
                    context = await browser.new_context(
                        user_agent=self._user_agent,
                        java_script_enabled=True,
                    )
                    page = await context.new_page()
                    await page.goto(
                        url,
                        timeout=_PATCHRIGHT_TIMEOUT_MS,
                        wait_until="domcontentloaded",
                    )
                    html = await page.content()
                finally:
                    await browser.close()
        except Exception as exc:
            raise ExtractionError(
                f"patchright failed for {url}: {exc}", url=url
            ) from exc

        raw_text = self._sanitize_text(self._extract_text_from_html(html, url))

        if len(raw_text) < _MIN_CONTENT_LENGTH:
            return None

        if len(raw_text) < _PAYWALL_CHECK_MAX_LENGTH and self._is_paywall(raw_text):
            raise PaywallError(f"Hard paywall detected at {url}", url=url)

        return self._build_canonical(
            source_type="web_article",
            extraction_quality="full",
            raw_text=raw_text,
            title=self._extract_title_from_html(html),
            url=url,
        )

    # ------------------------------------------------------------------
    # Step 3: Crawl4AI extraction
    # ------------------------------------------------------------------

    async def _extract_with_crawl4ai(
        self,
        url: str,
        quality_override: str | None = None,
    ) -> CanonicalDocument | None:
        """Use Crawl4AI to extract the full article content.

        Crawl4AI launches a headless Chromium browser that:
          - Renders JavaScript (handles React/Next.js/Vue SPAs)
          - Removes navigation, ads, and boilerplate
          - Returns clean markdown of the article body

        Args:
            url:             The URL to crawl.
            quality_override: Force a specific extraction_quality value.

        Returns:
            CanonicalDocument on success, None if content is too short.

        Raises:
            PaywallError: If paywall markers are detected in the content.
            ExtractionError: If Crawl4AI fails to fetch the page.
        """
        try:
            from crawl4ai import AsyncWebCrawler  # lazy import — heavy dependency
        except ImportError:
            raise ExtractionError(
                "crawl4ai is not installed. Run: uv add crawl4ai"
            )

        try:
            async with AsyncWebCrawler(verbose=False) as crawler:
                result = await crawler.arun(
                    url=url,
                    word_count_threshold=10,
                    remove_overlay_elements=True,  # removes soft paywall overlays
                    user_agent=self._user_agent,
                    page_timeout=int(self._http_timeout * 1000),
                )
        except Exception as exc:
            raise ExtractionError(
                f"Crawl4AI failed for {url}: {exc}", url=url
            ) from exc

        if not result.success:
            raise ExtractionError(
                f"Crawl4AI reported failure for {url}: {result.error_message}",
                url=url,
            )

        # Use markdown output for clean, structured text
        raw_text = result.markdown or result.cleaned_html or ""
        raw_text = self._sanitize_text(raw_text)

        # Reject suspiciously short content (soft extraction failure)
        if len(raw_text) < _MIN_CONTENT_LENGTH:
            return None  # caller will try next fallback

        # Detect hard paywalls — only meaningful when content is short.
        # Pages with substantial text were clearly accessible; subscription
        # CTAs in the page chrome (Substack, Medium, etc.) would otherwise
        # cause false positives on fully-public free articles.
        if len(raw_text) < _PAYWALL_CHECK_MAX_LENGTH and self._is_paywall(raw_text):
            raise PaywallError(
                f"Hard paywall detected at {url}", url=url
            )

        quality = quality_override or "full"
        title = result.metadata.get("title", "") if result.metadata else ""
        author = result.metadata.get("author") if result.metadata else None
        published_raw = result.metadata.get("published_time") if result.metadata else None
        published_at = self._parse_date(published_raw)

        return self._build_canonical(
            source_type="web_article",
            extraction_quality=quality,  # type: ignore[arg-type]
            raw_text=raw_text,
            title=title,
            author=author,
            url=url,
            published_at=published_at,
        )

    # ------------------------------------------------------------------
    # Steps 4+5: Wayback Machine → metadata-only tail
    # ------------------------------------------------------------------

    async def _wayback_then_metadata(self, url: str) -> CanonicalDocument:
        """Run the Wayback Machine fallback followed by metadata-only as final catch.

        Called when all extraction steps have failed or a paywall was detected.
        Encapsulates Steps 4+5 to avoid duplicating the tail in every PaywallError
        handler in extract().

        Args:
            url: The original URL (not an archive URL).

        Returns:
            CanonicalDocument with extraction_quality "partial" or "metadata_only".
        """
        try:
            archive_url = await self._get_wayback_url(url)
            if archive_url:
                self.logger.info("WebExtractor: Wayback snapshot found: %s", archive_url)
                doc = await self._run_with_timeout(
                    self._extract_with_crawl4ai(archive_url, quality_override="partial"),
                    timeout_seconds=self._http_timeout,
                    description="Wayback extraction",
                )
                if doc is not None:
                    return doc  # type: ignore[return-value]
        except Exception as exc:
            self.logger.warning("WebExtractor: Wayback fallback failed for %s: %s", url, exc)

        self.logger.info("WebExtractor: degrading to metadata_only for %s", url)
        return await self._build_metadata_only(url, source_type="web_article")

    # ------------------------------------------------------------------
    # Wayback Machine API
    # ------------------------------------------------------------------

    async def _get_wayback_url(self, url: str) -> str | None:
        """Query the Wayback Machine API for the most recent snapshot.

        Uses the Wayback Machine Availability API (free, no auth required):
            https://archive.org/wayback/available?url={url}

        Args:
            url: The original URL to look up in the archive.

        Returns:
            The archived URL string, or None if no snapshot exists.
        """
        wayback_api = "https://archive.org/wayback/available"
        params = {"url": url}

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    wayback_api,
                    params=params,
                    headers={"User-Agent": self._user_agent},
                )
                response.raise_for_status()
                data = response.json()

            snapshot = data.get("archived_snapshots", {}).get("closest", {})
            if snapshot.get("available") and snapshot.get("url"):
                return snapshot["url"]

        except Exception as exc:
            self.logger.debug("Wayback Machine API error for %s: %s", url, exc)

        return None

    # ------------------------------------------------------------------
    # HTML parsing helpers (used by Steps 1 + 2)
    # ------------------------------------------------------------------

    def _extract_text_from_html(self, html: str, url: str = "") -> str:
        """Extract clean article body text from raw HTML using trafilatura.

        trafilatura finds the main content zone by scoring DOM blocks on text
        density and position, then strips boilerplate (nav, footer, sidebar).
        Falls back to naive regex tag-stripping when trafilatura returns None
        (e.g. minimal error pages or bare redirect stubs).

        Args:
            html: Raw HTML string from a fetch response.
            url:  Source URL — helps trafilatura with date/author heuristics.

        Returns:
            Extracted article text, or empty string on total failure.
        """
        try:
            import trafilatura  # lazy import

            text = trafilatura.extract(
                html,
                url=url or None,
                include_comments=False,
                include_tables=True,
                no_fallback=False,
                output_format="txt",
                favor_precision=True,
            )
            if text:
                return text
        except Exception as exc:
            self.logger.debug("trafilatura failed for %s: %s", url, exc)

        # Last-resort fallback: strip HTML tags with regex
        return re.sub(r"<[^>]+>", " ", html)

    def _extract_title_from_html(self, html: str) -> str:
        """Extract the page title from raw HTML.

        Tries og:title first (more accurate for articles), then falls back
        to the <title> tag. Avoids a second HTTP request since the HTML is
        already available from the fetch step.

        Args:
            html: Raw HTML string.

        Returns:
            Title string, or empty string if none found.
        """
        og = re.search(
            r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
            html,
            re.IGNORECASE,
        )
        if og:
            return og.group(1).strip()

        tag = re.search(r"<title[^>]*>([^<]+)</title>", html, re.IGNORECASE)
        if tag:
            return tag.group(1).strip()

        return ""

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------

    def _is_paywall(self, text: str) -> bool:
        """Return True if the extracted text looks like a paywall page.

        Checks against known paywall phrases. Case-insensitive, space-collapsed.
        Only called when content is below _PAYWALL_CHECK_MAX_LENGTH — pages with
        substantial content were clearly accessible regardless of marker presence.

        Args:
            text: The extracted page text to check.

        Returns:
            True if paywall markers are found in the text.
        """
        lower = text.lower().replace(" ", "")
        for marker in _PAYWALL_MARKERS:
            if marker.replace(" ", "") in lower:
                return True
        return False

    def _parse_date(self, raw: str | None) -> "datetime | None":
        """Parse a date string from page metadata.

        Handles ISO 8601 and common web date formats. Returns None on failure.

        Args:
            raw: Raw date string from og:published_time or similar.

        Returns:
            datetime object in UTC, or None if parsing fails.
        """
        if not raw:
            return None
        from datetime import datetime, timezone

        formats = [
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%d",
            "%B %d, %Y",
        ]
        for fmt in formats:
            try:
                dt = datetime.strptime(raw.strip(), fmt)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
            except ValueError:
                continue
        return None
