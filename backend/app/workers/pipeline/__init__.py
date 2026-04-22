"""
app/workers/pipeline — Ingestion Pipeline Package
==================================================
Provides the complete ingestion pipeline for CogniVoltAI.

Extractor hierarchy:
    BaseExtractor
    ├── WebExtractor
    ├── BaseVideoExtractor
    │   ├── YouTubeExtractor
    │   ├── TikTokVideoExtractor / TikTokProfileExtractor
    │   └── FileExtractor
    ├── BaseSocialMediaExtractor
    │   └── BaseInstagramExtractor
    │       ├── InstagramReelExtractor
    │       └── InstagramProfileExtractor
    └── TwitterExtractor (via BaseSocialMediaExtractor)
    └── LinkedInExtractor
"""
