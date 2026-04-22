"""
extractors/instagram_profile.py — Instagram Profile Extractor (T5)
===================================================================
Extracts public profile data from an Instagram profile URL. Produces an
entity seed document — not a summarisable article, but a structured profile
record that feeds directly into the knowledge graph as a person/brand node.

The raw_text is a concatenation of the profile bio and up to 10 recent post
captions. No video or audio is processed.

Quality rules:
    "full"         → bio + post captions retrieved
    "partial"      → bio only (post fetch failed or empty)
    "metadata_only"→ private profile or all accounts cooling

Routing note:
    CanonicalDocument.is_entity_seed returns True for "instagram_profile".
    The AI summarisation agent uses a person/brand profile prompt instead
    of the standard article summarisation prompt.

Class hierarchy:
    BaseExtractor
    └── BaseSocialMediaExtractor
        └── BaseInstagramExtractor
            └── InstagramProfileExtractor

Usage:
    pool = InstagramAccountPool(redis_client)
    extractor = InstagramProfileExtractor(content_item_id, user_id, pool)
    doc = await extractor.extract("https://www.instagram.com/natgeo/")
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
import uuid
from datetime import datetime, timezone

from app.workers.pipeline.errors import ExtractionError, RateLimitError
from app.workers.pipeline.extractors.base import BaseInstagramExtractor
from app.workers.pipeline.instagram_pool import InstagramAccountPool
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)


class InstagramProfileExtractor(BaseInstagramExtractor):
    """Extracts public Instagram profile data as an entity seed document.

    Fetches: username, display name, bio, follower/following counts,
    post count, external URL, and up to 10 recent post captions.

    Applies a 15–30 second randomised delay between each post caption
    fetch to stay within Instagram's rate limits.

    Args:
        content_item_id: FK to content_items.
        user_id:         Owner's user ID.
        pool:            The Instagram account pool manager.
        max_posts:       Maximum number of recent captions to fetch (default 10).
    """

    def __init__(
        self,
        content_item_id: uuid.UUID,
        user_id: uuid.UUID,
        pool: InstagramAccountPool,
        max_posts: int = 10,
    ) -> None:
        super().__init__(content_item_id, user_id)
        self._pool = pool
        self._max_posts = max_posts

    async def extract(self, url: str) -> CanonicalDocument:
        """Extract Instagram profile as an entity seed document.

        Args:
            url: Instagram profile URL (instagram.com/{username}/).

        Returns:
            CanonicalDocument with source_type="instagram_profile".

        Raises:
            RateLimitError: If all accounts are cooling — caller re-enqueues.
        """
        self.logger.info("InstagramProfileExtractor: processing %s", url)
        username = self._parse_instagram_username(url)

        # Get available account from pool
        account = await self._pool.get_next_available()
        if account is None:
            self.logger.warning(
                "InstagramProfileExtractor: all accounts cooling → metadata_only"
            )
            return await self._build_metadata_only(url, source_type="instagram_profile")

        try:
            loader = self._get_instaloader(account.session_file)

            # Step 1: Fetch profile metadata
            profile_data = await self._run_with_timeout(
                self._fetch_profile_metadata(loader, username),
                timeout_seconds=60.0,
                description="Instagram profile metadata",
            )

            # Check for private profiles
            if profile_data.get("is_private"):  # type: ignore[union-attr]
                self.logger.info(
                    "InstagramProfileExtractor: private profile %s → metadata_only", username
                )
                return self._build_canonical(
                    source_type="instagram_profile",
                    extraction_quality="metadata_only",
                    raw_text="",
                    title=f"@{username}",
                    author=username,
                    url=url,
                )

            # Step 2: Fetch recent post captions (rate-limited)
            captions = await self._run_with_timeout(
                self._fetch_post_captions(loader, profile_data["profile"], self._max_posts),  # type: ignore[index]
                timeout_seconds=600.0,  # up to 10 minutes — each post has 15–30s delay
                description="Instagram profile captions",
            )

            # Build entity_hints from deduplicated hashtags across all captions
            all_hashtags = self._aggregate_hashtags(captions)  # type: ignore[arg-type]

            # Build raw_text: bio first, then captions
            bio = profile_data.get("bio", "")  # type: ignore[union-attr]
            caption_texts = [c["caption"] for c in captions if c.get("caption")]  # type: ignore[union-attr]
            parts = [bio] + caption_texts if bio else caption_texts
            raw_text = "\n\n".join(p.strip() for p in parts if p.strip())

            quality = "full" if caption_texts else ("partial" if bio else "metadata_only")

            return self._build_canonical(
                source_type="instagram_profile",
                extraction_quality=quality,  # type: ignore[arg-type]
                raw_text=self._sanitize_text(raw_text),
                title=profile_data.get("full_name") or f"@{username}",  # type: ignore[union-attr]
                author=username,
                url=url,
                entity_hints=all_hashtags,
                media_refs=[profile_data.get("profile_pic_url", "")],  # type: ignore[union-attr]
            )

        except RateLimitError:
            await self._pool.mark_cooling(account.username)
            raise

        except Exception as exc:
            raise ExtractionError(
                f"Instagram profile extraction failed for {url}: {exc}", url=url
            ) from exc

        finally:
            await self._pool.release(account.username)

    # ------------------------------------------------------------------
    # Profile metadata fetch
    # ------------------------------------------------------------------

    async def _fetch_profile_metadata(
        self, loader: object, username: str
    ) -> dict[str, object]:
        """Fetch Instagram profile metadata via Instaloader.

        Args:
            loader:   Authenticated Instaloader instance.
            username: Instagram username.

        Returns:
            Dict with: profile (raw Profile object), full_name, bio,
            follower_count, following_count, post_count, is_private,
            profile_pic_url, external_url.

        Raises:
            RateLimitError: On 429.
            ExtractionError: On other failures.
        """
        loop = asyncio.get_event_loop()

        def _fetch_sync() -> dict[str, object]:
            import instaloader  # noqa: PLC0415

            try:
                profile = instaloader.Profile.from_username(loader.context, username)  # type: ignore[attr-defined]
                return {
                    "profile": profile,
                    "full_name": profile.full_name,
                    "bio": profile.biography,
                    "follower_count": profile.followers,
                    "following_count": profile.followees,
                    "post_count": profile.mediacount,
                    "is_private": profile.is_private,
                    "profile_pic_url": profile.profile_pic_url,
                    "external_url": profile.external_url,
                }
            except instaloader.exceptions.TooManyRequestsException as exc:
                raise RateLimitError("Instagram 429 on profile fetch", platform="instagram") from exc
            except instaloader.exceptions.ProfileNotExistsException as exc:
                raise ExtractionError(f"Instagram profile not found: {username}") from exc
            except Exception as exc:
                raise ExtractionError(f"Profile fetch failed for {username}: {exc}") from exc

        return await loop.run_in_executor(None, _fetch_sync)

    # ------------------------------------------------------------------
    # Post caption fetch (rate-limited)
    # ------------------------------------------------------------------

    async def _fetch_post_captions(
        self, loader: object, profile: object, max_posts: int
    ) -> list[dict[str, object]]:
        """Fetch the most recent post captions with rate-limit delays.

        A 15–30 second randomised delay is inserted between each post
        fetch. For up to 10 posts this adds 2.5–5 minutes to total
        extraction time — this is expected and acceptable.

        Args:
            loader:    Authenticated Instaloader instance.
            profile:   Instaloader Profile object.
            max_posts: Maximum number of posts to fetch.

        Returns:
            List of dicts: [{caption, hashtags, timestamp}, ...].
        """
        loop = asyncio.get_event_loop()
        results: list[dict[str, object]] = []

        def _fetch_one_sync(post: object) -> dict[str, object]:
            """Fetch a single post caption synchronously."""
            # Apply randomised delay to mimic human browsing
            delay = random.uniform(15.0, 30.0)
            time.sleep(delay)
            return {
                "caption": getattr(post, "caption", "") or "",
                "hashtags": list(getattr(post, "caption_hashtags", []) or []),
                "timestamp": getattr(post, "date_utc", None),
            }

        try:
            # Get the profile's post iterator synchronously
            posts = await loop.run_in_executor(None, lambda: list(profile.get_posts()))  # type: ignore[attr-defined]

            for post in posts[:max_posts]:
                try:
                    post_data = await loop.run_in_executor(None, _fetch_one_sync, post)
                    results.append(post_data)
                    self.logger.debug(
                        "Fetched caption %d/%d for profile", len(results), max_posts
                    )
                except RateLimitError:
                    self.logger.warning("Rate limit during caption fetch — stopping early")
                    break
                except Exception as exc:
                    self.logger.warning("Caption fetch failed for one post: %s", exc)
                    continue

        except Exception as exc:
            self.logger.warning("Could not iterate profile posts: %s", exc)

        return results

    # ------------------------------------------------------------------
    # Hashtag aggregation
    # ------------------------------------------------------------------

    def _aggregate_hashtags(self, captions: list[dict[str, object]]) -> list[str]:
        """Build a deduplicated list of hashtags from all fetched captions.

        Args:
            captions: List of caption dicts from _fetch_post_captions.

        Returns:
            Deduplicated list of hashtag strings (without '#' prefix).
        """
        seen: set[str] = set()
        result: list[str] = []
        for caption_data in captions:
            for tag in caption_data.get("hashtags", []):
                tag_str = str(tag).lstrip("#").lower()
                if tag_str and tag_str not in seen:
                    seen.add(tag_str)
                    result.append(tag_str)
        return result
