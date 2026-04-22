"""
tests/test_pipeline/test_errors.py — Error Hierarchy Tests (T10)
=================================================================
Tests the error hierarchy, retry eligibility, user message formatting,
and graceful degradation routing rules.
"""

import pytest

from app.workers.pipeline.errors import (
    ExtractionError,
    FileTooLargeError,
    IngestionError,
    LinkedInCaptchaError,
    LinkedInSessionExpiredError,
    PaywallError,
    RateLimitError,
    TwitterLibraryError,
    UnsupportedTypeError,
    ValidationError,
    format_user_error_message,
    is_retryable,
)


# ---------------------------------------------------------------------------
# Error hierarchy
# ---------------------------------------------------------------------------

class TestErrorHierarchy:
    def test_paywall_is_extraction_error(self) -> None:
        assert issubclass(PaywallError, ExtractionError)

    def test_rate_limit_is_extraction_error(self) -> None:
        assert issubclass(RateLimitError, ExtractionError)

    def test_linkedin_captcha_is_extraction_error(self) -> None:
        assert issubclass(LinkedInCaptchaError, ExtractionError)

    def test_linkedin_session_expired_is_extraction_error(self) -> None:
        assert issubclass(LinkedInSessionExpiredError, ExtractionError)

    def test_twitter_library_error_is_extraction_error(self) -> None:
        assert issubclass(TwitterLibraryError, ExtractionError)

    def test_extraction_error_is_ingestion_error(self) -> None:
        assert issubclass(ExtractionError, IngestionError)

    def test_validation_error_is_ingestion_error(self) -> None:
        assert issubclass(ValidationError, IngestionError)

    def test_file_too_large_is_ingestion_error(self) -> None:
        assert issubclass(FileTooLargeError, IngestionError)

    def test_unsupported_type_is_ingestion_error(self) -> None:
        assert issubclass(UnsupportedTypeError, IngestionError)


# ---------------------------------------------------------------------------
# Retry eligibility
# ---------------------------------------------------------------------------

class TestIsRetryable:
    def test_plain_extraction_error_is_retryable(self) -> None:
        assert is_retryable(ExtractionError("network timeout")) is True

    def test_paywall_error_not_retryable(self) -> None:
        assert is_retryable(PaywallError("paywall detected")) is False

    def test_rate_limit_not_retryable(self) -> None:
        assert is_retryable(RateLimitError("429")) is False

    def test_linkedin_captcha_not_retryable(self) -> None:
        assert is_retryable(LinkedInCaptchaError("captcha")) is False

    def test_linkedin_session_expired_not_retryable(self) -> None:
        assert is_retryable(LinkedInSessionExpiredError("expired")) is False

    def test_twitter_library_error_not_retryable(self) -> None:
        assert is_retryable(TwitterLibraryError("graphql broken")) is False

    def test_validation_error_not_retryable(self) -> None:
        assert is_retryable(ValidationError("schema violation")) is False

    def test_file_too_large_not_retryable(self) -> None:
        assert is_retryable(FileTooLargeError("big.pdf", 100.0)) is False

    def test_unsupported_type_not_retryable(self) -> None:
        assert is_retryable(UnsupportedTypeError("zip")) is False


# ---------------------------------------------------------------------------
# Error construction
# ---------------------------------------------------------------------------

class TestErrorConstruction:
    def test_rate_limit_error_stores_platform(self) -> None:
        err = RateLimitError("429", platform="instagram", username="throwaway_1")
        assert err.platform == "instagram"
        assert err.username == "throwaway_1"

    def test_rate_limit_default_platform(self) -> None:
        err = RateLimitError("429")
        assert err.platform == "other"
        assert err.username is None

    def test_file_too_large_attributes(self) -> None:
        err = FileTooLargeError("big.pdf", 75.3, limit_mb=50)
        assert err.filename == "big.pdf"
        assert err.size_mb == 75.3
        assert err.limit_mb == 50

    def test_unsupported_type_attributes(self) -> None:
        err = UnsupportedTypeError("zip")
        assert err.source == "zip"

    def test_ingestion_error_url_attribute(self) -> None:
        err = ExtractionError("fail", url="https://example.com")
        assert err.url == "https://example.com"

    def test_error_repr(self) -> None:
        err = RateLimitError("429", platform="twitter", url="https://x.com/a/status/1")
        assert "RateLimitError" in repr(err)


# ---------------------------------------------------------------------------
# User error messages
# ---------------------------------------------------------------------------

class TestFormatUserErrorMessage:
    def test_paywall_message(self) -> None:
        msg = format_user_error_message(PaywallError("paywall"))
        assert "paywall" in msg.lower()

    def test_rate_limit_message_mentions_retry(self) -> None:
        msg = format_user_error_message(RateLimitError("429"))
        assert "retry" in msg.lower() or "queue" in msg.lower()

    def test_captcha_message(self) -> None:
        msg = format_user_error_message(LinkedInCaptchaError("captcha"))
        assert "linkedin" in msg.lower() or "captcha" in msg.lower() or "blocking" in msg.lower()

    def test_session_expired_message(self) -> None:
        msg = format_user_error_message(LinkedInSessionExpiredError("expired"))
        assert "expired" in msg.lower() or "team" in msg.lower()

    def test_twitter_library_message(self) -> None:
        msg = format_user_error_message(TwitterLibraryError("broken"))
        assert "twitter" in msg.lower() or "x" in msg.lower() or "notified" in msg.lower()

    def test_file_too_large_message(self) -> None:
        msg = format_user_error_message(FileTooLargeError("big.pdf", 75.0))
        assert "50 mb" in msg.lower() or "large" in msg.lower()

    def test_unsupported_type_message(self) -> None:
        msg = format_user_error_message(UnsupportedTypeError("zip"))
        assert "supported" in msg.lower()

    def test_plain_extraction_error_message(self) -> None:
        msg = format_user_error_message(ExtractionError("timeout"))
        # Should return a generic fallback message
        assert len(msg) > 10
        assert isinstance(msg, str)

    def test_all_errors_return_non_empty_message(self) -> None:
        errors = [
            PaywallError("p"),
            RateLimitError("r"),
            LinkedInCaptchaError("c"),
            LinkedInSessionExpiredError("e"),
            TwitterLibraryError("t"),
            ValidationError("v"),
            FileTooLargeError("f.pdf", 1.0),
            UnsupportedTypeError("x"),
            ExtractionError("generic"),
        ]
        for err in errors:
            msg = format_user_error_message(err)
            assert msg, f"Empty message for {type(err).__name__}"
