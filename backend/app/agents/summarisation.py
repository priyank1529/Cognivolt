"""
agents/summarisation.py — Summarisation Agent
==============================================
Produces a 50-80 word factual summary of a content item's raw text.

For short articles (needs_chunking=False, < 10,000 words): single API call.
For long articles (needs_chunking=True, >= 10,000 words): chunk → per-chunk
summaries → merge call. This prevents exceeding the context window while
preserving coverage across the full document.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# Approximate token budgets — gpt-4o-mini context is 128k but we stay conservative
_CHUNK_CHAR_LIMIT: int = 24_000   # ~6,000 tokens at ~4 chars/token
_TRUNCATE_SINGLE: int = 32_000    # cap for single-shot summarisation

_SYSTEM_SINGLE = (
    "You are a concise summariser. "
    "Return a single paragraph of exactly 50-80 words that captures the core thesis, "
    "key findings, and practical implications of the article. "
    "Do not use bullet points. Do not start with 'This article'. "
    "Write in present tense."
)

_SYSTEM_CHUNK = (
    "You are a concise summariser. "
    "Summarise the following section of a longer article in 20-40 words. "
    "Focus on the main point of this section only."
)

_SYSTEM_MERGE = (
    "You are a concise summariser. "
    "You have been given a list of section summaries from a long article. "
    "Synthesise them into a single coherent paragraph of exactly 50-80 words "
    "that captures the article's core thesis and practical implications. "
    "Do not list sections. Write in present tense."
)

from app.agents.client import get_openai_client


def _chunk_text(text: str) -> list[str]:
    """Split text into chunks of at most _CHUNK_CHAR_LIMIT characters, breaking at newlines."""
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + _CHUNK_CHAR_LIMIT
        if end >= len(text):
            chunks.append(text[start:])
            break
        # Try to break at a paragraph boundary
        boundary = text.rfind("\n\n", start, end)
        if boundary == -1:
            boundary = text.rfind("\n", start, end)
        if boundary == -1 or boundary <= start:
            boundary = end
        chunks.append(text[start:boundary])
        start = boundary
    return [c.strip() for c in chunks if c.strip()]


async def summarise(
    raw_text: str,
    title: str | None = None,
    needs_chunking: bool = False,
    user_note: str | None = None,
) -> str:
    """Generate a 50-80 word summary of raw_text.

    Args:
        raw_text:       Full article text from the extraction pipeline.
        title:          Optional article title used as context hint.
        needs_chunking: True when word count > 10,000 (set by normaliser).
        user_note:      Optional note from the user describing intent (e.g. "I want to implement
                        this in production"). Included in the prompt so the LLM understands what the
                        user intends to do with the content.

    Returns:
        Plain-text summary string. Falls back to title or truncated raw_text on failure.
    """
    client = get_openai_client()
    title_prefix = f"Title: {title}\n\n" if title else ""
    user_note_prefix = f"User intent: {user_note}\n\n" if user_note else ""

    if not needs_chunking:
        content = title_prefix + user_note_prefix + raw_text[:_TRUNCATE_SINGLE]
        try:
            response = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": _SYSTEM_SINGLE},
                    {"role": "user", "content": content},
                ],
                max_tokens=200,
                temperature=0.3,
            )
            return (response.choices[0].message.content or "").strip()
        except Exception as exc:
            logger.warning("summarise: single-shot call failed: %s", exc)
            return _fallback_summary(title, raw_text)

    # Chunked path: summarise each chunk, then merge
    chunks = _chunk_text(raw_text)
    logger.info("summarise: chunking %d chars into %d chunks", len(raw_text), len(chunks))

    chunk_summaries: list[str] = []
    for i, chunk in enumerate(chunks):
        try:
            response = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": _SYSTEM_CHUNK},
                    {"role": "user", "content": chunk},
                ],
                max_tokens=100,
                temperature=0.3,
            )
            chunk_summaries.append((response.choices[0].message.content or "").strip())
        except Exception as exc:
            logger.warning("summarise: chunk %d/%d failed: %s", i + 1, len(chunks), exc)

    if not chunk_summaries:
        return _fallback_summary(title, raw_text)

    # Merge chunk summaries
    merge_input = title_prefix + user_note_prefix + "\n\n".join(
        f"Section {i + 1}: {s}" for i, s in enumerate(chunk_summaries)
    )
    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": _SYSTEM_MERGE},
                {"role": "user", "content": merge_input},
            ],
            max_tokens=200,
            temperature=0.3,
        )
        return (response.choices[0].message.content or "").strip()
    except Exception as exc:
        logger.warning("summarise: merge call failed: %s — using first chunk summary", exc)
        return chunk_summaries[0]


def _fallback_summary(title: str | None, raw_text: str) -> str:
    if title:
        return title
    return raw_text[:300].strip()
