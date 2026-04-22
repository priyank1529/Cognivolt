"""
agents/embeddings.py — Embedding Generator (Gemini Embedding 2)
================================================================
Generates two vector embeddings for a content item using gemini-embedding-2:

  content_embedding (1536d) — dense semantic representation of the article body.
      Used for: cosine similarity search, graph edge creation (semantic edges).

  intent_embedding (768d)  — action-type prefixed embedding of a short excerpt.
      Used for: surfacing content with similar intent (e.g. "what else should I IMPLEMENT?").
      The [ACTION_TYPE] prefix shifts the embedding space so that items with the same
      action type cluster together, while still preserving semantic similarity.

Model: gemini-embedding-2 (configurable via GEMINI_EMBEDDING_MODEL env var)
Dimensions: 1536 (content) and 768 (intent) — both are recommended MRL breakpoints
"""

from __future__ import annotations

import logging
import os

from google.genai import types

from app.agents.client import get_genai_client

logger = logging.getLogger(__name__)

# Model name — configurable to switch between preview and GA releases
_EMBEDDING_MODEL: str = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2")

# Character limits sent to the embedding API
_CONTENT_TRUNCATE: int = 32_000   # ~8,000 tokens
_INTENT_TRUNCATE: int = 8_000     # ~2,000 tokens


async def generate_embeddings(
    raw_text: str,
    action_type: str,
) -> tuple[list[float], list[float]]:
    """Generate content and intent embeddings for a content item.

    Two separate API calls are made because they use different input text and
    different output dimensions.

    Args:
        raw_text:    Full article text (truncated internally).
        action_type: Classifier output — READ | EXPERIMENT | IMPLEMENT | SHARE.

    Returns:
        Tuple of (content_embedding, intent_embedding) as float lists.

    Raises:
        RuntimeError: If either embedding call fails. The Celery task marks
                      the item as failed and retries via its retry policy.
    """
    client = get_genai_client()

    content_input = raw_text[:_CONTENT_TRUNCATE]
    intent_input = f"[{action_type}] {raw_text[:_INTENT_TRUNCATE]}"

    try:
        content_response = await client.aio.models.embed_content(
            model=_EMBEDDING_MODEL,
            contents=content_input,
            config=types.EmbedContentConfig(
                output_dimensionality=1536,
            ),
        )
        content_embedding = list(content_response.embeddings[0].values)
    except Exception as exc:
        raise RuntimeError(f"generate_embeddings: content embedding call failed: {exc}") from exc

    try:
        intent_response = await client.aio.models.embed_content(
            model=_EMBEDDING_MODEL,
            contents=intent_input,
            config=types.EmbedContentConfig(
                output_dimensionality=768,
            ),
        )
        intent_embedding = list(intent_response.embeddings[0].values)
    except Exception as exc:
        raise RuntimeError(f"generate_embeddings: intent embedding call failed: {exc}") from exc

    logger.debug(
        "generate_embeddings: content=%dd intent=%dd action_type=%s",
        len(content_embedding), len(intent_embedding), action_type,
    )
    return content_embedding, intent_embedding
