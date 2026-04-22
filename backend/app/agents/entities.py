"""
agents/entities.py — Entity Extraction Agent
=============================================
Extracts structured entities from a content item using GPT-4o mini.

Returns a dict with 5 lists:
  - concepts:      Abstract ideas, methodologies, frameworks
  - tools:         Software libraries, APIs, platforms, CLIs
  - people:        Named individuals mentioned
  - organizations: Companies, institutions, teams
  - topics:        Broad subject areas / tags

The summary is passed as additional context to improve extraction quality
without sending the full raw_text twice.

Input is truncated to _TRUNCATE_CHARS to stay within token budget.
On JSON parse failure, returns an empty dict with all lists empty — never raises.
"""

from __future__ import annotations

import json
import logging

from app.agents.client import get_openai_client

logger = logging.getLogger(__name__)

_TRUNCATE_CHARS: int = 16_000   # ~4,000 tokens at ~4 chars/token

_SYSTEM = """You are an entity extraction engine.

Given an article and its summary, extract structured entities in these 5 categories:
- concepts:      Abstract ideas, methodologies, techniques, or frameworks discussed
- tools:         Software libraries, APIs, platforms, programming languages, or CLI tools
- people:        Named individuals (first + last name when available)
- organizations: Companies, research institutions, open-source projects, or teams
- topics:        Broad subject areas this article belongs to (e.g. "machine learning", "devops")

Rules:
- Each list should contain 0-10 items
- Use canonical names (e.g. "React" not "reactjs", "OpenAI" not "openai")
- If a category has no entries, return an empty list
- Return ONLY valid JSON matching this schema exactly:

{
  "concepts": ["..."],
  "tools": ["..."],
  "people": ["..."],
  "organizations": ["..."],
  "topics": ["..."]
}"""

_EMPTY_ENTITIES: dict[str, list[str]] = {
    "concepts": [],
    "tools": [],
    "people": [],
    "organizations": [],
    "topics": [],
}

async def extract_entities(
    raw_text: str,
    summary: str,
    user_note: str | None = None,
) -> dict[str, list[str]]:
    """Extract structured entities from article text.

    Args:
        raw_text: Full article text (truncated to _TRUNCATE_CHARS).
        summary:  Pre-computed 50-80 word summary used as context hint.
        user_note: Optional note from the user describing intent.

    Returns:
        Dict with keys: concepts, tools, people, organizations, topics.
        Returns _EMPTY_ENTITIES on any failure — never raises.
    """
    client = get_openai_client()
    user_note_prefix = f"User intent: {user_note}\n\n" if user_note else ""
    user_content = user_note_prefix + f"Summary: {summary}\n\nArticle:\n{raw_text[:_TRUNCATE_CHARS]}"

    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": user_content},
            ],
            response_format={"type": "json_object"},
            max_tokens=500,
            temperature=0.1,
        )
        raw = (response.choices[0].message.content or "").strip()
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning("extract_entities: JSON parse failed: %s", exc)
        return dict(_EMPTY_ENTITIES)
    except Exception as exc:
        logger.warning("extract_entities: API call failed: %s", exc)
        return dict(_EMPTY_ENTITIES)

    # Normalise: ensure all 5 keys exist and values are lists of strings
    result: dict[str, list[str]] = {}
    for key in _EMPTY_ENTITIES:
        raw_val = parsed.get(key, [])
        result[key] = [str(v) for v in raw_val if v] if isinstance(raw_val, list) else []
    return result
