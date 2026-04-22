"""
extractors/linkedin.py — LinkedIn Extractor (T14)
==================================================
Extracts content from LinkedIn articles, posts, and public profiles.

LinkedIn is the most aggressively protected platform in this pipeline.
The extraction strategy is honest about this:

    Tier 1: Crawl4AI (no login) — works for many public articles
       └─ Success → extraction_quality: "full"
       └─ Fail    → Tier 2

    Tier 2: Playwright + session cookie (one stored LinkedIn session)
       └─ Success → extraction_quality: "full" or "partial"
       └─ CAPTCHA detected → LinkedInCaptchaError → metadata_only
       └─ Login redirect  → LinkedInSessionExpiredError → Sentry alert
       └─ Fail    → metadata_only

    Final fallback: Open Graph metadata_only (always succeeds)

Platform reality:
    - A higher metadata_only rate is expected and acceptable for LinkedIn
    - LinkedIn sessions last 30–90 days (calendar reminder to refresh)
    - The session health endpoint alerts when the session expires
    - Never retry rapidly — it increases CAPTCHA probability

Profile extraction:
    LinkedIn profiles (/in/*) are entity seeds, not articles.
    Uses Playwright to extract name, headline, about section, activity.
    source_type: "linkedin_profile"

Class hierarchy:
    BaseExtractor
    └── LinkedInExtractor

Usage:
    extractor = LinkedInExtractor(content_item_id, user_id)
    doc = await extractor.extract("https://linkedin.com/pulse/article-slug")
"""

from __future__ import annotations

import logging
import os
import uuid
from urllib.parse import urlparse

from app.workers.pipeline.errors import (
    ExtractionError,
    LinkedInCaptchaError,
    LinkedInSessionExpiredError,
)
from app.workers.pipeline.extractors.base import BaseExtractor
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)

# Minimum content length to consider extraction successful
_MIN_CONTENT_LENGTH = 200

# LinkedIn session file path — configured via env var
_DEFAULT_SESSION_FILE = "/secrets/linkedin_session.json"

# Minimum delay between LinkedIn Playwright requests (seconds)
_MIN_REQUEST_DELAY = 30.0


class LinkedInExtractor(BaseExtractor):
    """Extracts LinkedIn articles, posts, and profiles.

    Uses a two-tier strategy: Crawl4AI (fast, no auth) then Playwright
    with a saved session cookie. Degrades gracefully on CAPTCHA or
    session expiry — never blocks the pipeline.

    Args:
        content_item_id:    FK to content_items.
        user_id:            Owner's user ID.
        session_file:       Path to the saved LinkedIn Playwright session JSON.
        playwright_timeout: Hard timeout for Playwright operations (ms).
    """

    def __init__(
        self,
        content_item_id: uuid.UUID,
        user_id: uuid.UUID,
        session_file: str | None = None,
        playwright_timeout: int = 20_000,
    ) -> None:
        super().__init__(content_item_id, user_id)
        self._session_file = session_file or os.environ.get(
            "LINKEDIN_SESSION_FILE", _DEFAULT_SESSION_FILE
        )
        self._playwright_timeout = playwright_timeout

    async def extract(self, url: str) -> CanonicalDocument:
        """Extract LinkedIn content using the two-tier strategy.

        Routes to profile or article/post extraction based on URL.

        Args:
            url: LinkedIn URL (article, post, or profile).

        Returns:
            CanonicalDocument appropriate for the URL type.
        """
        self.logger.info("LinkedInExtractor: processing %s", url)

        if self._is_profile_url(url):
            return await self._extract_profile(url)
        else:
            return await self._extract_article(url)

    # ------------------------------------------------------------------
    # Article / post extraction
    # ------------------------------------------------------------------

    async def _extract_article(self, url: str) -> CanonicalDocument:
        """Extract a LinkedIn article or post using Crawl4AI → Playwright chain.

        Args:
            url: LinkedIn article/post URL.

        Returns:
            CanonicalDocument with source_type="linkedin_article".
        """
        # Tier 1: Crawl4AI (no login, fast)
        text = await self._try_crawl4ai(url)
        if text:
            self.logger.info("LinkedInExtractor: Crawl4AI succeeded for %s", url)
            return self._build_canonical(
                source_type="linkedin_article",
                extraction_quality="full",
                raw_text=self._sanitize_text(text),
                title=self._extract_title_from_text(text),
                url=url,
            )

        # Tier 2: Playwright with session cookie
        try:
            text, title = await self._try_playwright(url)
            if text:
                self.logger.info("LinkedInExtractor: Playwright succeeded for %s", url)
                return self._build_canonical(
                    source_type="linkedin_article",
                    extraction_quality="full" if len(text) > 500 else "partial",
                    raw_text=self._sanitize_text(text),
                    title=title or "",
                    url=url,
                )

        except LinkedInCaptchaError as exc:
            self._report_and_alert("CAPTCHA detected", url, exc)
        except LinkedInSessionExpiredError as exc:
            self._report_and_alert("Session expired — ops action required", url, exc)
        except Exception as exc:
            self.logger.warning("LinkedInExtractor: Playwright failed for %s: %s", url, exc)

        # Final fallback
        self.logger.info("LinkedInExtractor: degrading to metadata_only for %s", url)
        return await self._build_metadata_only(url, source_type="linkedin_article")

    # ------------------------------------------------------------------
    # Profile extraction
    # ------------------------------------------------------------------

    async def _extract_profile(self, url: str) -> CanonicalDocument:
        """Extract a LinkedIn profile as an entity seed document.

        Args:
            url: LinkedIn profile URL (/in/{username}).

        Returns:
            CanonicalDocument with source_type="linkedin_profile".
        """
        try:
            text, title = await self._try_playwright(url)
            if text:
                return self._build_canonical(
                    source_type="linkedin_profile",
                    extraction_quality="partial",  # profiles rarely yield full structured data
                    raw_text=self._sanitize_text(text),
                    title=title or "",
                    url=url,
                )
        except LinkedInSessionExpiredError as exc:
            self._report_and_alert("Session expired during profile fetch", url, exc)
        except LinkedInCaptchaError as exc:
            self._report_and_alert("CAPTCHA during profile fetch", url, exc)
        except Exception as exc:
            self.logger.warning("LinkedInExtractor: profile Playwright failed: %s", exc)

        return await self._build_metadata_only(url, source_type="linkedin_profile")

    # ------------------------------------------------------------------
    # Crawl4AI extraction
    # ------------------------------------------------------------------

    async def _try_crawl4ai(self, url: str) -> str | None:
        """Attempt extraction with Crawl4AI (no login required).

        Args:
            url: LinkedIn URL to crawl.

        Returns:
            Cleaned text if extraction succeeded, None otherwise.
        """
        try:
            from crawl4ai import AsyncWebCrawler  # lazy import

            async with AsyncWebCrawler(verbose=False) as crawler:
                result = await crawler.arun(
                    url=url,
                    user_agent=self._user_agent,
                    page_timeout=int(self._http_timeout * 1000),
                    remove_overlay_elements=True,
                )

            if not result.success:
                return None

            text = result.markdown or result.cleaned_html or ""
            if len(text) < _MIN_CONTENT_LENGTH:
                return None

            # Reject if LinkedIn redirected to login
            if "join linkedin" in text.lower() or "sign in" in text.lower()[:200]:
                return None

            return text

        except Exception as exc:
            self.logger.debug("Crawl4AI failed for LinkedIn %s: %s", url, exc)
            return None

    # ------------------------------------------------------------------
    # Playwright extraction
    # ------------------------------------------------------------------

    async def _try_playwright(self, url: str) -> tuple[str, str]:
        """Extract LinkedIn page content using Playwright with session cookie.

        Args:
            url: LinkedIn URL.

        Returns:
            Tuple of (content_text, page_title).

        Raises:
            LinkedInSessionExpiredError: If session has expired (login redirect).
            LinkedInCaptchaError:        If CAPTCHA challenge is detected.
            ExtractionError:             On other Playwright failures.
        """
        try:
            from playwright.async_api import async_playwright  # lazy import
        except ImportError:
            raise ExtractionError(
                "playwright is not installed. Run: pip install playwright"
            )

        if not os.path.isfile(self._session_file):
            raise LinkedInSessionExpiredError(
                f"LinkedIn session file not found: {self._session_file}. "
                "Run the setup procedure in ops/account-setup.md."
            )

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                storage_state=self._session_file,
                user_agent=self._user_agent,
                viewport={"width": 1280, "height": 800},
            )
            page = await context.new_page()

            try:
                await page.goto(url, timeout=self._playwright_timeout)
                await page.wait_for_load_state("networkidle", timeout=self._playwright_timeout)

                # Session expiry check — LinkedIn redirects to login page
                if "linkedin.com/login" in page.url or "authwall" in page.url:
                    raise LinkedInSessionExpiredError(
                        f"LinkedIn session expired — redirected to login from {url}"
                    )

                # CAPTCHA detection
                captcha_selectors = [
                    ".captcha-challenge",
                    "[data-test='captcha']",
                    "#challenge-form",
                ]
                for selector in captcha_selectors:
                    if await page.query_selector(selector):
                        raise LinkedInCaptchaError(
                            f"LinkedIn CAPTCHA detected at {url}"
                        )

                # Extract main content
                content = await page.inner_text("main") or ""
                if not content:
                    # Fallback: body text
                    content = await page.inner_text("body") or ""

                title = await page.title() or ""

                return content, title

            finally:
                await browser.close()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _is_profile_url(self, url: str) -> bool:
        """Return True if the URL is a LinkedIn profile (/in/ path).

        Args:
            url: LinkedIn URL to check.

        Returns:
            True for profile pages, False for articles/posts.
        """
        parsed = urlparse(url)
        return parsed.path.startswith("/in/")

    def _extract_title_from_text(self, text: str) -> str:
        """Extract a title from the first line of extracted text.

        Args:
            text: Extracted article text.

        Returns:
            First non-empty line, truncated to 200 chars.
        """
        for line in text.splitlines():
            stripped = line.strip()
            if stripped:
                return stripped[:200]
        return ""

    def _report_and_alert(self, msg: str, url: str, exc: Exception) -> None:
        """Log an error and report to Sentry.

        Used for CAPTCHA and session expiry events that require ops attention.

        Args:
            msg: Human-readable description of the event.
            url: The URL being processed.
            exc: The exception that was raised.
        """
        self.logger.error("LinkedIn %s at %s: %s", msg, url, exc)
        try:
            import sentry_sdk  # lazy import — optional
            sentry_sdk.capture_exception(
                exc,
                extras={"url": url, "msg": msg, "component": "linkedin_extractor"},
            )
        except ImportError:
            pass
