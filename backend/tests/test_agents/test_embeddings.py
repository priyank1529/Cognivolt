"""
tests/test_agents/test_embeddings.py
=====================================
TDD RED phase: Tests for the Gemini Embedding 2 based embedding generator.

All tests mock the Google GenAI client — no real API calls are made.
Each test is designed to fail initially (RED) until embeddings.py is
rewritten to use gemini-embedding-2 via the google-genai SDK.

Pattern: Import the function INSIDE the patch() block so the module
resolves get_genai_client after the patch is active (same pattern as
test_user_note_in_agents.py).
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_embed_response(values: list[float]) -> MagicMock:
    """Build a mock response matching google-genai embed_content shape.

    Shape: response.embeddings[0].values → list[float]
    """
    embedding_obj = MagicMock()
    embedding_obj.values = values
    response = MagicMock()
    response.embeddings = [embedding_obj]
    return response


def _build_mock_genai_client(
    content_values: list[float] | None = None,
    intent_values: list[float] | None = None,
    content_side_effect: Exception | None = None,
    intent_side_effect: Exception | None = None,
) -> MagicMock:
    """Build a mock genai client with aio.models.embed_content configured.

    The mock tracks separate calls: first call → content, second call → intent.
    """
    mock_client = MagicMock()

    side_effects = []
    if content_side_effect:
        side_effects.append(content_side_effect)
    else:
        side_effects.append(_make_embed_response(content_values or [0.1] * 1536))

    if intent_side_effect:
        side_effects.append(intent_side_effect)
    else:
        side_effects.append(_make_embed_response(intent_values or [0.2] * 768))

    mock_client.aio.models.embed_content = AsyncMock(side_effect=side_effects)
    return mock_client


# ---------------------------------------------------------------------------
# Test: correct dimensions returned
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_generate_embeddings_returns_correct_dimensions():
    """Content embedding should be 1536d, intent embedding should be 768d."""
    content_vals = [0.1] * 1536
    intent_vals = [0.2] * 768
    mock_client = _build_mock_genai_client(content_vals, intent_vals)

    with patch("app.agents.embeddings.get_genai_client", return_value=mock_client):
        from app.agents.embeddings import generate_embeddings
        content_emb, intent_emb = await generate_embeddings(
            "Some article text", "READ"
        )

    assert len(content_emb) == 1536
    assert len(intent_emb) == 768


# ---------------------------------------------------------------------------
# Test: correct model & output_dimensionality for content embedding
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_content_embedding_uses_correct_model_and_dimensionality():
    """Content embedding call should use gemini-embedding-2 with output_dimensionality=1536."""
    mock_client = _build_mock_genai_client()

    with patch("app.agents.embeddings.get_genai_client", return_value=mock_client):
        from app.agents.embeddings import generate_embeddings
        await generate_embeddings("Some text", "READ")

    # First call is content embedding
    first_call = mock_client.aio.models.embed_content.call_args_list[0]
    assert first_call.kwargs["model"] == "gemini-embedding-2"
    assert first_call.kwargs["config"].output_dimensionality == 1536


# ---------------------------------------------------------------------------
# Test: correct model & output_dimensionality for intent embedding
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_intent_embedding_uses_correct_model_and_dimensionality():
    """Intent embedding call should use gemini-embedding-2 with output_dimensionality=768."""
    mock_client = _build_mock_genai_client()

    with patch("app.agents.embeddings.get_genai_client", return_value=mock_client):
        from app.agents.embeddings import generate_embeddings
        await generate_embeddings("Some text", "IMPLEMENT")

    # Second call is intent embedding
    second_call = mock_client.aio.models.embed_content.call_args_list[1]
    assert second_call.kwargs["model"] == "gemini-embedding-2"
    assert second_call.kwargs["config"].output_dimensionality == 768


# ---------------------------------------------------------------------------
# Test: intent input is prefixed with [ACTION_TYPE]
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_intent_input_is_prefixed_with_action_type():
    """Intent content should start with '[IMPLEMENT] ...'."""
    mock_client = _build_mock_genai_client()

    with patch("app.agents.embeddings.get_genai_client", return_value=mock_client):
        from app.agents.embeddings import generate_embeddings
        await generate_embeddings("Hello world article", "IMPLEMENT")

    # Second call is intent embedding — check the contents arg
    second_call = mock_client.aio.models.embed_content.call_args_list[1]
    intent_content = second_call.kwargs["contents"]
    assert intent_content.startswith("[IMPLEMENT] ")
    assert "Hello world article" in intent_content


# ---------------------------------------------------------------------------
# Test: content text is truncated at _CONTENT_TRUNCATE
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_content_text_is_truncated():
    """Text longer than _CONTENT_TRUNCATE should be truncated."""
    long_text = "x" * 50_000  # well over the 32,000 limit
    mock_client = _build_mock_genai_client()

    with patch("app.agents.embeddings.get_genai_client", return_value=mock_client):
        from app.agents.embeddings import generate_embeddings, _CONTENT_TRUNCATE
        await generate_embeddings(long_text, "READ")

    first_call = mock_client.aio.models.embed_content.call_args_list[0]
    content_sent = first_call.kwargs["contents"]
    assert len(content_sent) == _CONTENT_TRUNCATE


# ---------------------------------------------------------------------------
# Test: intent text is truncated at _INTENT_TRUNCATE
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_intent_text_is_truncated():
    """Intent text (excluding prefix) should be truncated at _INTENT_TRUNCATE."""
    long_text = "y" * 20_000  # well over the 8,000 limit
    mock_client = _build_mock_genai_client()

    with patch("app.agents.embeddings.get_genai_client", return_value=mock_client):
        from app.agents.embeddings import generate_embeddings, _INTENT_TRUNCATE
        await generate_embeddings(long_text, "READ")

    second_call = mock_client.aio.models.embed_content.call_args_list[1]
    intent_sent = second_call.kwargs["contents"]
    # "[READ] " prefix (7 chars) + truncated text
    prefix = "[READ] "
    assert intent_sent.startswith(prefix)
    text_after_prefix = intent_sent[len(prefix):]
    assert len(text_after_prefix) == _INTENT_TRUNCATE


# ---------------------------------------------------------------------------
# Test: content embedding failure raises RuntimeError
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_content_embedding_failure_raises_runtime_error():
    """When content embedding call fails, a RuntimeError should be raised."""
    mock_client = _build_mock_genai_client(
        content_side_effect=Exception("API timeout"),
    )

    with patch("app.agents.embeddings.get_genai_client", return_value=mock_client):
        from app.agents.embeddings import generate_embeddings

        with pytest.raises(RuntimeError, match="content embedding call failed"):
            await generate_embeddings("Some text", "READ")


# ---------------------------------------------------------------------------
# Test: intent embedding failure raises RuntimeError
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_intent_embedding_failure_raises_runtime_error():
    """When intent embedding call fails (content succeeded), RuntimeError is raised."""
    mock_client = _build_mock_genai_client(
        intent_side_effect=Exception("Rate limited"),
    )

    with patch("app.agents.embeddings.get_genai_client", return_value=mock_client):
        from app.agents.embeddings import generate_embeddings

        with pytest.raises(RuntimeError, match="intent embedding call failed"):
            await generate_embeddings("Some text", "READ")


# ---------------------------------------------------------------------------
# Test: custom model name from GEMINI_EMBEDDING_MODEL env var
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_custom_model_from_env_variable(monkeypatch):
    """When GEMINI_EMBEDDING_MODEL is set, that model name should be used."""
    mock_client = _build_mock_genai_client()

    with patch("app.agents.embeddings.get_genai_client", return_value=mock_client):
        import app.agents.embeddings as emb_module
        # Patch the module-level model name to simulate env var override
        monkeypatch.setattr(emb_module, "_EMBEDDING_MODEL", "gemini-embedding-2-preview")

        await emb_module.generate_embeddings("Hello", "SHARE")

    first_call = mock_client.aio.models.embed_content.call_args_list[0]
    assert first_call.kwargs["model"] == "gemini-embedding-2-preview"

    second_call = mock_client.aio.models.embed_content.call_args_list[1]
    assert second_call.kwargs["model"] == "gemini-embedding-2-preview"

