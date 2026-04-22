"""
pipeline/errors.py — Ingestion Error Hierarchy
===============================================
Defines every exception that can be raised during the ingestion pipeline.
The hierarchy is the key to graceful degradation: callers check the type
to decide whether to retry, rotate an account, degrade quality, or fail
immediately with a user-readable message.

Design rules:
  - IngestionError  → base for all ingestion-specific errors
  - ExtractionError → retryable subtypes (network, temporary server errors)
  - Hard errors     → subclass IngestionError directly (no retry value)

Error routing matrix:
  PaywallError              → degrade to metadata_only, no retry
  RateLimitError            → rotate account + delayed re-enqueue, no immediate retry
  LinkedInCaptchaError      → degrade to metadata_only, Sentry alert, no retry
  LinkedInSessionExpiredError → ops action required, Sentry alert, no retry
  TwitterLibraryError       → degrade to metadata_only, Sentry alert, no retry
  ExtractionError (base)    → retry up to 3× with exponential backoff
  ValidationError           → immediate fail (bug in extractor contract)
  FileTooLargeError         → immediate fail (hard limit)
  UnsupportedTypeError      → immediate fail (unknown source type)

Usage:
    from app.workers.pipeline.errors import (
        PaywallError, RateLimitError, is_retryable, format_user_error_message
    )

    try:
        doc = await extractor.extract(url)
    except PaywallError:
        doc = degrade_to_metadata_only(url, title, description)
    except RateLimitError:
        rotate_account(); re_enqueue_with_delay()
    except ExtractionError as e:
        if is_retryable(e):
            raise  # Celery autoretry will handle this
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------

class IngestionError(Exception):
    """Root exception for all errors raised by the ingestion pipeline.

    Never catch this directly — catch the specific subtype so that different
    errors receive the correct treatment (retry / degrade / immediate fail).

    Attributes:
        message:   Developer-readable description of what went wrong.
        user_msg:  Optional human-readable message shown in the UI.
        url:       Source URL that triggered the error (for Sentry context).
    """

    def __init__(
        self,
        message: str,
        user_msg: str | None = None,
        url: str | None = None,
    ) -> None:
        super().__init__(message)
        self.user_msg = user_msg or message
        self.url = url

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(message={str(self)!r}, url={self.url!r})"


# ---------------------------------------------------------------------------
# Retryable extraction errors  (Celery autoretry_for)
# ---------------------------------------------------------------------------

class ExtractionError(IngestionError):
    """Generic retryable extraction failure.

    Raised when a network call fails, a server returns 5xx, or a library
    throws an unexpected exception. Celery retries up to 3× with exponential
    backoff (2 s → 8 s → 32 s) before declaring the item ``failed``.

    Subtypes that are NOT retried (rotate / degrade instead):
        RateLimitError, PaywallError, LinkedInCaptchaError,
        LinkedInSessionExpiredError, TwitterLibraryError.
    """


class PaywallError(ExtractionError):
    """Hard paywall detected — full content is inaccessible.

    The extraction degrades to metadata_only automatically. No retry is
    attempted because re-fetching the same URL will produce the same result.

    Callers should catch this, log it at INFO level (not error), and build a
    metadata_only CanonicalDocument using the og:title / og:description.
    """


class RateLimitError(ExtractionError):
    """The platform has rate-limited our request (HTTP 429 or equivalent).

    This is NOT retried immediately — the handler must:
      1. Call account_pool.mark_cooling(username) for Instagram / Twitter.
      2. Re-enqueue the Celery task with a delayed ETA (25 min Instagram,
         15 min Twitter).

    The ``platform`` attribute identifies which account pool to rotate.

    Attributes:
        platform: "instagram" | "twitter" | "tiktok" | "linkedin" | "other"
        username: The account that hit the limit (for Instagram / Twitter).
    """

    def __init__(
        self,
        message: str,
        platform: str = "other",
        username: str | None = None,
        url: str | None = None,
    ) -> None:
        super().__init__(message, url=url)
        self.platform = platform
        self.username = username


class LinkedInCaptchaError(ExtractionError):
    """LinkedIn's CAPTCHA challenge page was detected.

    Playwright saw the challenge DOM element. Degrading to metadata_only is
    the correct response. A Sentry alert is sent so ops can investigate
    whether the session needs rotating or IP cool-down is required.

    Never retry — rapid retries increase detection probability.
    """


class LinkedInSessionExpiredError(ExtractionError):
    """The saved LinkedIn session cookie has expired.

    Playwright was redirected to linkedin.com/login. An ops action is
    required: re-run the session capture script and update the secret file.

    Never retry — every attempt will hit the login redirect until the
    session is refreshed.
    """


class TwitterLibraryError(ExtractionError):
    """twscrape raised an unexpected exception (likely a GraphQL breaking change).

    X/Twitter updates its internal API endpoints every 2–4 weeks. When this
    happens, twscrape throws until its maintainers push a fix.

    Degrading to metadata_only is the correct response. A Sentry alert fires
    so the team knows to update twscrape.

    Never retry — the same error will recur until the library is patched.
    """


# ---------------------------------------------------------------------------
# Hard-fail errors  (no retry)
# ---------------------------------------------------------------------------

class ValidationError(IngestionError):
    """An extractor returned a CanonicalDocument that violates the schema.

    This is a programming error — the extractor contract was broken.
    Fail immediately and send to Sentry so the bug is fixed.
    """


class FileTooLargeError(IngestionError):
    """The uploaded file exceeds the maximum allowed size (default 50 MB).

    Fail immediately with a 413-equivalent error. The user is told the limit.
    Do not retry — the file size will not change.
    """

    def __init__(
        self,
        filename: str,
        size_mb: float,
        limit_mb: int = 50,
    ) -> None:
        msg = f"File '{filename}' ({size_mb:.1f} MB) exceeds the {limit_mb} MB limit."
        super().__init__(msg, user_msg=msg)
        self.filename = filename
        self.size_mb = size_mb
        self.limit_mb = limit_mb


class UnsupportedTypeError(IngestionError):
    """The URL or file type is not supported by any extractor.

    Fail immediately. The user is shown a clear message listing what is
    supported. Do not retry.
    """

    def __init__(self, source: str) -> None:
        msg = f"Unsupported content type: '{source}'. Check the list of supported sources."
        super().__init__(msg, user_msg=msg)
        self.source = source


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

#: Set of error types that Celery should auto-retry on.
RETRYABLE_ERRORS: tuple[type[IngestionError], ...] = (ExtractionError,)

#: Set of error types that should NOT be retried (degrade / ops action).
NON_RETRYABLE_ERRORS: tuple[type[IngestionError], ...] = (
    PaywallError,
    RateLimitError,
    LinkedInCaptchaError,
    LinkedInSessionExpiredError,
    TwitterLibraryError,
    ValidationError,
    FileTooLargeError,
    UnsupportedTypeError,
)


def is_retryable(error: IngestionError) -> bool:
    """Return True if Celery should auto-retry on this error.

    Retryable = generic ExtractionError (network, 5xx).
    Non-retryable = any more specific subtype (paywall, rate-limit, etc.).

    The check is done via MRO: an error is retryable only if it is a plain
    ExtractionError that has NOT been further specialised.

    Args:
        error: The exception caught in the Celery task.

    Returns:
        True → pass to Celery ``autoretry_for``.
        False → handle explicitly (degrade / rotate / fail).

    Example:
        try:
            doc = await extractor.extract(url)
        except IngestionError as e:
            if is_retryable(e):
                raise  # Celery will retry
            handle_non_retryable(e)
    """
    return type(error) is ExtractionError


def format_user_error_message(error: IngestionError) -> str:
    """Convert an IngestionError into a human-readable UI message.

    The message is stored in ``content_items.error_message`` and shown in
    the dashboard. Never expose stack traces or internal details here.

    Args:
        error: The IngestionError raised during extraction.

    Returns:
        A short, friendly string explaining what went wrong and what the
        user can do about it.
    """
    msg_map: dict[type[IngestionError], str] = {
        PaywallError: (
            "This content is behind a paywall. "
            "We saved the title and description — add a note to capture the key points."
        ),
        RateLimitError: (
            "The platform is temporarily throttling our requests. "
            "Your item has been queued and will retry automatically in ~25 minutes."
        ),
        LinkedInCaptchaError: (
            "LinkedIn is blocking automated access right now. "
            "We saved the page title — you can add a note manually."
        ),
        LinkedInSessionExpiredError: (
            "Our LinkedIn access has expired. "
            "The team has been notified and will restore access shortly."
        ),
        TwitterLibraryError: (
            "Twitter/X is temporarily inaccessible. "
            "The team has been notified. Your item will be retried once access is restored."
        ),
        FileTooLargeError: (
            f"File too large — the maximum size is 50 MB. "
            "Please split the file or paste the key sections as text."
        ),
        UnsupportedTypeError: (
            "This content type is not yet supported. "
            "Supported sources: web articles, YouTube, Instagram, TikTok, "
            "Twitter/X, LinkedIn, PDF, DOCX, PPTX, TXT."
        ),
        ValidationError: (
            "An internal error occurred while processing this item. "
            "The team has been notified."
        ),
    }

    # Walk MRO to find the most specific match
    for error_type in type(error).__mro__:
        if error_type in msg_map:
            return msg_map[error_type]  # type: ignore[index]

    # Fallback for plain ExtractionError or unknown subtypes
    return (
        "We could not extract content from this URL. "
        "Please check the link and try again, or add a note manually."
    )
