from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    app_name: str = "CogniVault"
    version: str = "1.0.0"
    environment: str = "development"
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:3000"]

    # Database — required, no default (fail fast if missing)
    database_url: str

    # Supabase
    supabase_url: str = ""
    supabase_publishable_key: str = ""  # safe for client-side use
    supabase_secret_key: str = ""       # server-side only — never expose to clients
    # JWT verification uses JWKS (RS256): {supabase_url}/auth/v1/.well-known/jwks.json

    # Auth — JWKS cache and JWT validation
    jwks_cache_ttl_seconds: int = 600
    jwks_stale_grace_seconds: int = 300
    jwt_audience: str = "authenticated"
    supabase_service_role_key: str = ""
    supabase_webhook_secret: str = ""

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # LLM
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    google_api_key: str = ""

    # Whisper (Groq cloud API — free tier, fast) / YouTube Data API v3 (Tier 0)
    groq_api_key: str = ""      # Groq Whisper API key (optional — falls back to local faster-whisper)
    youtube_api_key: str = ""   # YouTube Data API v3 key for Tier 0 extraction (optional)

    # Notion
    notion_client_id: str = ""
    notion_client_secret: str = ""

    # Email
    resend_api_key: str = ""

    # Error tracking
    sentry_dsn: str = ""

    # ── Instagram Account Pool ────────────────────────────────────────────
    instagram_account_1_username: str = ""
    instagram_account_1_session_file: str = "/secrets/instaloader_session_1"
    instagram_account_2_username: str = ""
    instagram_account_2_session_file: str = "/secrets/instaloader_session_2"
    instagram_account_3_username: str = ""
    instagram_account_3_session_file: str = "/secrets/instaloader_session_3"
    instagram_cooldown_min_minutes: int = 20
    instagram_cooldown_max_minutes: int = 30
    instagram_request_delay_min_seconds: float = 15.0
    instagram_request_delay_max_seconds: float = 30.0

    # ── Twitter/X Account Pool ────────────────────────────────────────────
    twitter_account_1_username: str = ""
    twitter_account_1_email: str = ""
    twitter_account_1_password: str = ""
    twitter_account_1_cookies_file: str = "/secrets/twscrape_cookies_1.json"
    twitter_account_2_username: str = ""
    twitter_account_2_email: str = ""
    twitter_account_2_password: str = ""
    twitter_account_2_cookies_file: str = "/secrets/twscrape_cookies_2.json"
    twitter_accounts_db: str = "/secrets/twscrape_accounts.db"
    twitter_cooldown_minutes: int = 15
    twitter_thread_max_depth: int = 10

    # ── LinkedIn ──────────────────────────────────────────────────────────
    linkedin_session_file: str = "/secrets/linkedin_session.json"
    linkedin_request_delay_seconds: float = 30.0
    linkedin_playwright_timeout_ms: int = 20_000

    # ── TikTok ────────────────────────────────────────────────────────────
    tiktok_request_delay_seconds: float = 4.0

    # ── Extraction Config ─────────────────────────────────────────────────
    web_extraction_timeout_seconds: float = 15.0
    file_extraction_timeout_seconds: float = 60.0
    max_file_size_mb: int = 50
    max_content_length_chars: int = 50_000
    chunking_threshold_words: int = 10_000

    # ── Whisper (faster-whisper) ──────────────────────────────────────────
    whisper_model_size: str = "small"     # tiny | base | small | medium | large-v3
    whisper_device: str = "cpu"           # cpu | cuda

    # ── Celery Queues ─────────────────────────────────────────────────────
    celery_ingestion_concurrency: int = 10
    celery_instagram_delay_minutes: int = 25
    celery_twitter_delay_minutes: int = 15

    # ── Wayback Machine ───────────────────────────────────────────────────
    wayback_api_url: str = "https://archive.org/wayback/available"
    wayback_timeout_seconds: float = 10.0

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: object) -> list[str]:
        """Allow CORS_ORIGINS to be a comma-separated string in .env files.

        Docker and Railway pass env vars as plain strings, so
        CORS_ORIGINS="http://localhost:3000,https://app.example.com"
        must be split into a list before Pydantic validates it.
        If v is already a list (e.g. from a .env file parsed as TOML), pass through.
        """
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v  # type: ignore[return-value]

    @property
    def is_development(self) -> bool:
        """True when ENVIRONMENT=development — enables SQL echo, /docs, /redoc."""
        return self.environment == "development"

    @property
    def is_production(self) -> bool:
        """True when ENVIRONMENT=production — disables debug tooling."""
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """Return the cached Settings singleton.

    @lru_cache ensures the .env file is read exactly once per process.
    Import the `settings` module-level variable instead of calling this
    directly — it is pre-called at module import time for convenience.
    """
    return Settings()


settings = get_settings()
