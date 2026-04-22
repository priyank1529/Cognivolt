"""
extractors/twitter.py — Twitter/X Extractor (T13)
==================================================
Extracts tweet text, author, and thread context from Twitter/X URLs
using twscrape — the most actively maintained free Python Twitter
scraping library as of 2026.

IMPORTANT — Platform fragility:
    X/Twitter changes its internal GraphQL endpoints every 2–4 weeks.
    twscrape maintainers track these changes, but breakages happen.
    Always catch exceptions broadly and degrade to metadata_only gracefully
    rather than blocking the pipeline on a library failure.

Thread detection logic:
    A tweet is part of a thread if its ``in_reply_to_user_id`` equals
    the tweet's own ``user.id`` (self-reply). We walk up to 10 levels.
    source_type is set to "twitter_thread" when > 1 tweet is found.

Quality rules:
    "full"         → tweet text + thread context (if applicable) retrieved
    "metadata_only"→ protected account, twscrape failure, or all accounts cooling

Class hierarchy:
    BaseExtractor
    └── BaseSocialMediaExtractor
        └── TwitterExtractor

Usage:
    pool = TwitterAccountPool(redis_client)
    extractor = TwitterExtractor(content_item_id, user_id, pool)
    doc = await extractor.extract("https://x.com/sama/status/1234567890")
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid

from app.workers.pipeline.errors import (
    ExtractionError,
    RateLimitError,
    TwitterLibraryError,
)
from app.workers.pipeline.extractors.base import BaseSocialMediaExtractor
from app.workers.pipeline.twitter_pool import TwitterAccountPool
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)

# Maximum thread depth to reconstruct (prevents infinite loops)
_MAX_THREAD_DEPTH = 10
# Separator between tweets in a thread
_THREAD_SEPARATOR = "\n\n---\n\n"


class TwitterExtractor(BaseSocialMediaExtractor):
    """Extracts tweet text and thread context from Twitter/X.

    Requires at least one active throwaway account in the Twitter account
    pool. On 429: marks account as cooling, raises RateLimitError.
    On twscrape library errors: degrades to metadata_only, sends Sentry alert.

    Args:
        content_item_id: FK to content_items.
        user_id:         Owner's user ID.
        pool:            Twitter account pool manager.
    """

    _platform = "twitter"

    def __init__(
        self,
        content_item_id: uuid.UUID,
        user_id: uuid.UUID,
        pool: TwitterAccountPool,
    ) -> None:
        super().__init__(content_item_id, user_id)
        self._pool = pool

    async def extract(self, url: str) -> CanonicalDocument:
        """Extract tweet and optional thread context.

        Args:
            url: Twitter/X tweet URL (x.com/{user}/status/{id}).

        Returns:
            CanonicalDocument with source_type "twitter_tweet" or "twitter_thread".
        """
        self.logger.info("TwitterExtractor: processing %s", url)
        tweet_id = self._parse_tweet_id(url)
        if not tweet_id:
            raise ExtractionError(
                f"Could not parse tweet ID from URL: {url}", url=url
            )

        # Get available account from pool
        result = await self._pool.get_api()
        if result is None:
            self.logger.warning("TwitterExtractor: all accounts cooling → metadata_only")
            return await self._build_metadata_only(url, source_type="twitter_tweet")

        api, username = result

        try:
            tweets = await self._run_with_timeout(
                self._fetch_tweet_and_thread(api, int(tweet_id)),
                timeout_seconds=15.0,
                description="Twitter thread fetch",
            )

            if not tweets:
                # Empty result — likely protected/private account
                self.logger.info("TwitterExtractor: no tweets returned → metadata_only: %s", url)
                return await self._build_metadata_only(url, source_type="twitter_tweet")

            return self._build_from_tweets(tweets, url)  # type: ignore[arg-type]

        except RateLimitError:
            await self._pool.mark_cooling(username)
            raise

        except TwitterLibraryError as exc:
            # Alert Sentry — likely a GraphQL breaking change
            self._report_library_error(exc, url)
            return await self._build_metadata_only(url, source_type="twitter_tweet")

        except Exception as exc:
            raise ExtractionError(
                f"Twitter extraction failed for {url}: {exc}", url=url
            ) from exc

        finally:
            await self._pool.release(username)

    # ------------------------------------------------------------------
    # Tweet + thread fetch
    # ------------------------------------------------------------------

    async def _fetch_tweet_and_thread(
        self, api: object, tweet_id: int
    ) -> list[dict[str, object]]:
        """Fetch a tweet and reconstruct its thread if applicable.

        First fetches the target tweet. If it is a self-reply (in_reply_to
        the same author), recursively fetches parent tweets up to
        _MAX_THREAD_DEPTH levels.

        Args:
            api:      twscrape API instance.
            tweet_id: Integer tweet ID.

        Returns:
            List of tweet dicts in chronological order (earliest first).
            Single-element list for non-thread tweets.

        Raises:
            RateLimitError:      On HTTP 429.
            TwitterLibraryError: On twscrape internal errors.
        """
        try:
            # Fetch the target tweet
            tweet = await api.tweet_details(tweet_id)  # type: ignore[attr-defined]
            if tweet is None:
                return []

            tweet_data = self._tweet_to_dict(tweet)

            # Check if this tweet is part of a thread (self-reply chain)
            tweets_in_order = [tweet_data]
            current = tweet

            for _ in range(_MAX_THREAD_DEPTH - 1):
                reply_to_id = getattr(current, "inReplyToTweetId", None)
                reply_to_user = getattr(current, "inReplyToUser", None)
                current_author_id = current.user.id if hasattr(current, "user") else None

                # Thread condition: replying to own tweet
                if (
                    reply_to_id
                    and reply_to_user
                    and hasattr(reply_to_user, "id")
                    and reply_to_user.id == current_author_id
                ):
                    parent = await api.tweet_details(reply_to_id)  # type: ignore[attr-defined]
                    if parent is None:
                        break
                    tweets_in_order.insert(0, self._tweet_to_dict(parent))
                    current = parent
                else:
                    break  # Not a self-reply — stop traversal

            return tweets_in_order

        except Exception as exc:
            err_str = str(exc).lower()
            if "429" in err_str or "rate limit" in err_str or "too many" in err_str:
                raise RateLimitError(
                    f"Twitter 429 on tweet {tweet_id}", platform="twitter"
                ) from exc
            # Any other exception is a library/GraphQL change
            raise TwitterLibraryError(
                f"twscrape error for tweet {tweet_id}: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Tweet → dict converter
    # ------------------------------------------------------------------

    def _tweet_to_dict(self, tweet: object) -> dict[str, object]:
        """Convert a twscrape Tweet object to a plain dict.

        Extracts only the fields we need, providing safe defaults for
        any attributes that may not exist (twscrape schema changes often).

        Args:
            tweet: A twscrape Tweet object.

        Returns:
            Dict with: id, text, author_username, author_display_name,
            timestamp, like_count, retweet_count, quote_tweet_text.
        """
        text = getattr(tweet, "rawContent", "") or getattr(tweet, "content", "") or ""

        # Include quoted tweet content as context
        quoted = getattr(tweet, "quotedTweet", None)
        quoted_text = ""
        if quoted:
            quoted_raw = getattr(quoted, "rawContent", "") or ""
            quoted_author = ""
            if hasattr(quoted, "user") and hasattr(quoted.user, "username"):
                quoted_author = quoted.user.username
            if quoted_raw:
                quoted_text = f'\n\n[Quoting @{quoted_author}]: "{quoted_raw}"'

        user = getattr(tweet, "user", None)
        return {
            "id": str(getattr(tweet, "id", "")),
            "text": text + quoted_text,
            "author_username": getattr(user, "username", "") if user else "",
            "author_display_name": getattr(user, "displayname", "") if user else "",
            "timestamp": getattr(tweet, "date", None),
            "like_count": getattr(tweet, "likeCount", 0) or 0,
            "retweet_count": getattr(tweet, "retweetCount", 0) or 0,
        }

    # ------------------------------------------------------------------
    # CanonicalDocument builder
    # ------------------------------------------------------------------

    def _build_from_tweets(
        self, tweets: list[dict[str, object]], url: str
    ) -> CanonicalDocument:
        """Build a CanonicalDocument from a list of tweet dicts.

        Args:
            tweets: Ordered list of tweet dicts (earliest first).
            url:    Original tweet URL.

        Returns:
            CanonicalDocument with source_type "twitter_tweet" or "twitter_thread".
        """
        is_thread = len(tweets) > 1
        source_type = "twitter_thread" if is_thread else "twitter_tweet"

        # Join tweet texts with separator for threads
        tweet_texts = [t["text"] for t in tweets if t.get("text")]
        raw_text = _THREAD_SEPARATOR.join(str(t) for t in tweet_texts)

        # Use first tweet's author
        author = tweets[0].get("author_username") if tweets else None
        timestamp = tweets[0].get("timestamp") if tweets else None

        # Title: first ~100 chars of the first tweet
        first_text = str(tweets[0].get("text", "")) if tweets else ""
        title = first_text[:100] + ("..." if len(first_text) > 100 else "")

        return self._build_canonical(
            source_type=source_type,
            extraction_quality="full",
            raw_text=self._sanitize_text(raw_text),
            title=title,
            author=str(author) if author else None,
            url=url,
            published_at=timestamp,
        )

    # ------------------------------------------------------------------
    # URL parser
    # ------------------------------------------------------------------

    def _parse_tweet_id(self, url: str) -> str | None:
        """Extract tweet ID from a Twitter/X URL.

        Handles:
          - x.com/{username}/status/{id}
          - twitter.com/{username}/status/{id}

        Args:
            url: Twitter or X URL.

        Returns:
            Tweet ID string, or None if not found.
        """
        match = re.search(r"/status/(\d+)", url)
        return match.group(1) if match else None

    # ------------------------------------------------------------------
    # Sentry error reporting
    # ------------------------------------------------------------------

    def _report_library_error(self, exc: Exception, url: str) -> None:
        """Report a twscrape library error to Sentry.

        Called when twscrape throws an unexpected exception, which
        usually indicates a GraphQL breaking change by X/Twitter.

        Args:
            exc: The exception that was raised.
            url: The URL being processed when the error occurred.
        """
        self.logger.error(
            "twscrape library error — possible GraphQL breaking change. "
            "Check https://github.com/vladkens/twscrape for updates. "
            "URL: %s | Error: %s",
            url, exc,
        )
        try:
            import sentry_sdk  # lazy import — optional dependency
            sentry_sdk.capture_exception(
                exc,
                extras={"url": url, "component": "twitter_extractor"},
            )
        except ImportError:
            pass
