"""
agents/classifier.py — Action Type Classifier
==============================================
Classifies a content item into one of four action types using GPT-4o mini.

Action types (from CLAUDE.md spec):
  READ        — Conceptual or explanatory content to understand
  EXPERIMENT  — Code or framework to try out interactively in a REPL/sandbox
  IMPLEMENT   — Concrete technique or pattern to integrate into a project
  SHARE       — News, announcement, or insight worth forwarding to others

Returns a (action_type, confidence) tuple.
On parse failure, defaults to ("READ", 0.5) — never raises.
"""

from __future__ import annotations

import json
import logging

from app.agents.client import get_openai_client

logger = logging.getLogger(__name__)

_VALID_TYPES: frozenset[str] = frozenset({"READ", "EXPERIMENT", "IMPLEMENT", "SHARE"})
_DEFAULT_ACTION_TYPE = "READ"
_DEFAULT_CONFIDENCE = 0.5

_SYSTEM = """You are an action-type classifier for a personal knowledge management system.

Given the summary and key entities of an article, classify the article into exactly ONE of:

READ        — Conceptual or explanatory content. The reader should understand it, not act on it.
              Examples: introductory guides, opinion pieces, research papers, explanations of concepts.

EXPERIMENT  — Hands-on, try-it-yourself content. The reader should run code or explore a tool interactively.
              Examples: tutorials with a REPL, API playground walkthroughs, interactive demos.

IMPLEMENT   — Concrete technique to add to a real project. The reader should write production code.
              Examples: architecture patterns, library integrations, performance optimisations, design recipes.

SHARE       — News, announcements, or insights worth forwarding. The reader should send it to someone.
              Examples: product launches, industry news, job postings, conference announcements.

Return ONLY valid JSON:
{
  "action_type": "READ|EXPERIMENT|IMPLEMENT|SHARE",
  "confidence": 0.0-1.0
}"""

async def classify_action_type(
    summary: str,
    entities: dict[str, list[str]],
    user_note: str | None = None,
) -> tuple[str, float]:
    """Classify the content item's primary action type.

    Args:
        summary:  50-80 word summary from the summarisation agent.
        entities: Entity dict from the entity extraction agent.
        user_note: Optional note from the user describing intent.

    Returns:
        Tuple of (action_type, confidence) where action_type is one of
        READ | EXPERIMENT | IMPLEMENT | SHARE and confidence is 0.0–1.0.
        Defaults to ("READ", 0.5) on any failure.
    """
    client = get_openai_client()

    # Format entities as a brief bullet list to give the model more signal
    entity_lines: list[str] = []
    for category, items in entities.items():
        if items:
            entity_lines.append(f"{category}: {', '.join(items[:5])}")
    entity_text = "\n".join(entity_lines) if entity_lines else "none"

    user_note_prefix = f"User intent: {user_note}\n\n" if user_note else ""
    user_content = user_note_prefix + f"Summary: {summary}\n\nKey entities:\n{entity_text}"

    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": user_content},
            ],
            response_format={"type": "json_object"},
            max_tokens=80,
            temperature=0.1,
        )
        raw = (response.choices[0].message.content or "").strip()
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning("classify_action_type: JSON parse failed: %s", exc)
        return _DEFAULT_ACTION_TYPE, _DEFAULT_CONFIDENCE
    except Exception as exc:
        logger.warning("classify_action_type: API call failed: %s", exc)
        return _DEFAULT_ACTION_TYPE, _DEFAULT_CONFIDENCE

    action_type = str(parsed.get("action_type", _DEFAULT_ACTION_TYPE)).upper()
    if action_type not in _VALID_TYPES:
        logger.warning("classify_action_type: unknown action_type %r — defaulting to READ", action_type)
        action_type = _DEFAULT_ACTION_TYPE

    try:
        confidence = float(parsed.get("confidence", _DEFAULT_CONFIDENCE))
        confidence = max(0.0, min(1.0, confidence))
    except (TypeError, ValueError):
        confidence = _DEFAULT_CONFIDENCE

    return action_type, confidence
