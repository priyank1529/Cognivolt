"""
agents/client.py — Shared AI client factories
================================================
All AI agents must obtain their client instances through the factory
functions in this module rather than constructing them directly.

OpenAI (chat completions, entity extraction, classification):
    get_openai_client() → AsyncOpenAI
    - LangSmith tracing applied when LANGCHAIN_TRACING_V2=true
    - Client constructed at call time to pick up Celery env vars

Google GenAI (embeddings via Gemini Embedding 2):
    get_genai_client() → genai.Client
    - Reads GOOGLE_API_KEY from environment automatically
    - Used by the embedding agent for content + intent embeddings

Usage in agents:
    from app.agents.client import get_openai_client, get_genai_client

    async def my_agent(...):
        client = get_openai_client()
        response = await client.chat.completions.create(...)
"""

from __future__ import annotations

import os

from openai import AsyncOpenAI


def get_openai_client() -> AsyncOpenAI:
    """Return an AsyncOpenAI client, wrapped for LangSmith tracing when enabled.

    LangSmith tracing is activated by setting both:
      LANGCHAIN_TRACING_V2=true
      LANGSMITH_API_KEY=lsv2_...

    Optional tuning env vars:
      LANGSMITH_PROJECT   — project name shown in LangSmith UI (default: "cognivault")
      LANGSMITH_ENDPOINT  — custom LangSmith endpoint (default: https://api.smith.langchain.com)

    When LANGCHAIN_TRACING_V2 is absent or false, a plain AsyncOpenAI client is
    returned with zero overhead — safe to leave enabled in production configs.
    """
    client = AsyncOpenAI()

    tracing_enabled = os.getenv("LANGCHAIN_TRACING_V2", "").lower() in ("true", "1", "yes")
    if not tracing_enabled:
        return client

    try:
        from langsmith.wrappers import wrap_openai
        return wrap_openai(client)  # type: ignore[return-value]
    except ImportError:
        import logging
        logging.getLogger(__name__).warning(
            "LANGCHAIN_TRACING_V2=true but langsmith is not installed — tracing disabled"
        )
        return client


# ---------------------------------------------------------------------------
# Google GenAI client (Gemini Embedding 2)
# ---------------------------------------------------------------------------

from google import genai  # noqa: E402


def get_genai_client() -> genai.Client:
    """Return a Google GenAI client for embedding calls.

    The SDK reads GOOGLE_API_KEY from the environment automatically.
    Like get_openai_client, this is constructed at call time so
    Celery workers pick up env vars injected after process start.
    """
    return genai.Client()
