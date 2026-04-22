"""
tests/test_pipeline/test_router.py — URL & File Router Unit Tests (T1)
=======================================================================
Tests all URL classification patterns and file type detection.
Covers: YouTube, Instagram reel/profile, TikTok video/profile,
Twitter/X, LinkedIn article/profile, web fallback, file types, edge cases.
"""

import pytest

from app.workers.pipeline.errors import UnsupportedTypeError
from app.workers.pipeline.router import URLRouter, classify_url, classify_file


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def router() -> URLRouter:
    """Return a fresh URLRouter instance for each test."""
    return URLRouter()


# ---------------------------------------------------------------------------
# YouTube
# ---------------------------------------------------------------------------

class TestYouTubeClassification:
    def test_youtube_watch(self, router: URLRouter) -> None:
        assert router.classify_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "youtube"

    def test_youtu_be_short(self, router: URLRouter) -> None:
        assert router.classify_url("https://youtu.be/dQw4w9WgXcQ") == "youtube"

    def test_youtube_embed(self, router: URLRouter) -> None:
        assert router.classify_url("https://www.youtube.com/embed/dQw4w9WgXcQ") == "youtube"

    def test_youtube_shorts(self, router: URLRouter) -> None:
        assert router.classify_url("https://www.youtube.com/shorts/abc123") == "youtube"

    def test_youtube_no_www(self, router: URLRouter) -> None:
        assert router.classify_url("https://youtube.com/watch?v=abc123") == "youtube"


# ---------------------------------------------------------------------------
# Instagram
# ---------------------------------------------------------------------------

class TestInstagramClassification:
    def test_instagram_reel(self, router: URLRouter) -> None:
        assert router.classify_url("https://www.instagram.com/reel/Cx3kLmN1234/") == "instagram_reel"

    def test_instagram_reel_no_trailing_slash(self, router: URLRouter) -> None:
        assert router.classify_url("https://instagram.com/reel/AbCdEfGhIjK") == "instagram_reel"

    def test_instagram_post(self, router: URLRouter) -> None:
        # /p/ posts use the same extractor as reels
        assert router.classify_url("https://www.instagram.com/p/Cx3kLmN1234/") == "instagram_reel"

    def test_instagram_profile(self, router: URLRouter) -> None:
        assert router.classify_url("https://www.instagram.com/natgeo/") == "instagram_profile"

    def test_instagram_profile_no_trailing_slash(self, router: URLRouter) -> None:
        assert router.classify_url("https://instagram.com/natgeo") == "instagram_profile"

    def test_instagram_profile_not_reel_path(self, router: URLRouter) -> None:
        # /reel/ path must NOT be classified as profile
        result = router.classify_url("https://instagram.com/reel/XYZ123")
        assert result == "instagram_reel"
        assert result != "instagram_profile"

    def test_instagram_profile_not_stories(self, router: URLRouter) -> None:
        # /stories/ is not a profile — falls through to web_article
        result = router.classify_url("https://instagram.com/stories/natgeo/12345")
        assert result == "web_article"


# ---------------------------------------------------------------------------
# TikTok
# ---------------------------------------------------------------------------

class TestTikTokClassification:
    def test_tiktok_video(self, router: URLRouter) -> None:
        assert router.classify_url(
            "https://www.tiktok.com/@natgeo/video/1234567890"
        ) == "tiktok_video"

    def test_tiktok_video_no_www(self, router: URLRouter) -> None:
        assert router.classify_url(
            "https://tiktok.com/@user123/video/9876543210"
        ) == "tiktok_video"

    def test_tiktok_profile(self, router: URLRouter) -> None:
        assert router.classify_url("https://www.tiktok.com/@natgeo") == "tiktok_profile"

    def test_tiktok_profile_with_slash(self, router: URLRouter) -> None:
        assert router.classify_url("https://tiktok.com/@someuser/") == "tiktok_profile"

    def test_tiktok_video_not_profile(self, router: URLRouter) -> None:
        # video URL must NOT be classified as profile
        result = router.classify_url("https://tiktok.com/@user/video/12345")
        assert result == "tiktok_video"
        assert result != "tiktok_profile"


# ---------------------------------------------------------------------------
# Twitter/X
# ---------------------------------------------------------------------------

class TestTwitterClassification:
    def test_x_tweet(self, router: URLRouter) -> None:
        assert router.classify_url(
            "https://x.com/sama/status/1234567890"
        ) == "twitter_tweet"

    def test_twitter_dot_com_tweet(self, router: URLRouter) -> None:
        assert router.classify_url(
            "https://twitter.com/OpenAI/status/9876543210"
        ) == "twitter_tweet"

    def test_x_with_www(self, router: URLRouter) -> None:
        assert router.classify_url(
            "https://www.x.com/user123/status/111222333"
        ) == "twitter_tweet"

    def test_x_profile_no_status_is_web(self, router: URLRouter) -> None:
        # Profile pages (no /status/) fall through to web_article
        result = router.classify_url("https://x.com/sama")
        assert result == "web_article"


# ---------------------------------------------------------------------------
# LinkedIn
# ---------------------------------------------------------------------------

class TestLinkedInClassification:
    def test_linkedin_pulse_article(self, router: URLRouter) -> None:
        assert router.classify_url(
            "https://www.linkedin.com/pulse/article-title-author-123/"
        ) == "linkedin_article"

    def test_linkedin_posts(self, router: URLRouter) -> None:
        assert router.classify_url(
            "https://www.linkedin.com/posts/user_activity-123456789"
        ) == "linkedin_article"

    def test_linkedin_profile(self, router: URLRouter) -> None:
        assert router.classify_url(
            "https://www.linkedin.com/in/satya-nadella/"
        ) == "linkedin_profile"

    def test_linkedin_profile_no_www(self, router: URLRouter) -> None:
        assert router.classify_url(
            "https://linkedin.com/in/johnsmith"
        ) == "linkedin_profile"


# ---------------------------------------------------------------------------
# Web article fallback
# ---------------------------------------------------------------------------

class TestWebArticleClassification:
    def test_medium_article(self, router: URLRouter) -> None:
        assert router.classify_url("https://medium.com/some/article") == "web_article"

    def test_substack(self, router: URLRouter) -> None:
        assert router.classify_url("https://newsletter.substack.com/p/issue-42") == "web_article"

    def test_github_blog(self, router: URLRouter) -> None:
        assert router.classify_url("https://github.blog/2024/01/something") == "web_article"

    def test_arxiv(self, router: URLRouter) -> None:
        assert router.classify_url("https://arxiv.org/abs/2401.00001") == "web_article"

    def test_news_site(self, router: URLRouter) -> None:
        assert router.classify_url("https://techcrunch.com/2024/01/01/article") == "web_article"


# ---------------------------------------------------------------------------
# File classification
# ---------------------------------------------------------------------------

class TestFileClassification:
    def test_pdf(self, router: URLRouter) -> None:
        assert router.classify_file("research_paper.pdf") == "pdf"

    def test_docx(self, router: URLRouter) -> None:
        assert router.classify_file("report.docx") == "docx"

    def test_doc(self, router: URLRouter) -> None:
        assert router.classify_file("old_document.doc") == "docx"

    def test_pptx(self, router: URLRouter) -> None:
        assert router.classify_file("presentation.pptx") == "pptx"

    def test_txt(self, router: URLRouter) -> None:
        assert router.classify_file("notes.txt") == "txt"

    def test_md(self, router: URLRouter) -> None:
        assert router.classify_file("readme.md") == "txt"

    def test_mp4(self, router: URLRouter) -> None:
        assert router.classify_file("lecture.mp4") == "video_file"

    def test_mov(self, router: URLRouter) -> None:
        assert router.classify_file("video.mov") == "video_file"

    def test_webm(self, router: URLRouter) -> None:
        assert router.classify_file("clip.webm") == "video_file"

    def test_uppercase_extension(self, router: URLRouter) -> None:
        # Extensions are case-insensitive
        assert router.classify_file("Document.PDF") == "pdf"

    def test_unsupported_extension_raises(self, router: URLRouter) -> None:
        with pytest.raises(UnsupportedTypeError):
            router.classify_file("archive.zip")

    def test_exe_raises(self, router: URLRouter) -> None:
        with pytest.raises(UnsupportedTypeError):
            router.classify_file("malware.exe")


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_malformed_url_raises(self, router: URLRouter) -> None:
        with pytest.raises(UnsupportedTypeError):
            router.classify_url("not-a-url-at-all")

    def test_url_no_scheme_raises(self, router: URLRouter) -> None:
        with pytest.raises(UnsupportedTypeError):
            router.classify_url("medium.com/some/article")

    def test_module_level_classify_url(self) -> None:
        # Module-level shortcut works
        assert classify_url("https://youtube.com/watch?v=abc") == "youtube"

    def test_module_level_classify_file(self) -> None:
        assert classify_file("doc.pdf") == "pdf"
