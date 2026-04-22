"""
tests/test_agents/test_user_note_in_agents.py
==============================================
RED phase: Tests that user_note is passed into LLM context for all agents.

These tests verify that when a user provides a note at capture time,
that note reaches the LLM prompts in summarisation, entity extraction,
and action classification — letting the LLM understand what the user
intends to do with the content.

IMPORTANT: Import the function INSIDE the patch() block so the module
resolves get_openai_client after the patch is active. If the import
happens before patch(), summarise still holds a reference to the
original get_openai_client and the patch has no effect.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Summarisation agent
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_summarise_includes_user_note_in_prompt():
    """When user_note is provided, it appears in the LLM user prompt."""
    raw_text = "Some article content about Kubernetes networking."
    title = "Kubernetes Networking Guide"
    user_note = "I want to implement this in our production cluster"

    mock_response = MagicMock()
    mock_response.choices = [MagicMock(message=MagicMock(content="Summary of the article."))]

    with patch("app.agents.client.get_openai_client") as mock_get_client:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get_client.return_value = mock_client

        # Import inside patch so get_openai_client resolves to the mock
        from app.agents.summarisation import summarise
        await summarise(raw_text, title=title, user_note=user_note)

        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        user_message = call_kwargs["messages"][1]["content"]
        assert user_note in user_message
        assert title in user_message


@pytest.mark.asyncio
async def test_summarise_works_without_user_note():
    """Without user_note, summarise still works (backward compatibility)."""
    raw_text = "Some article content."
    title = "Test Article"

    mock_response = MagicMock()
    mock_response.choices = [MagicMock(message=MagicMock(content="Summary."))]

    with patch("app.agents.summarisation.get_openai_client") as mock_get_client:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get_client.return_value = mock_client

        from app.agents.summarisation import summarise
        result = await summarise(raw_text, title=title)

        assert result == "Summary."
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        user_message = call_kwargs["messages"][1]["content"]
        assert "Test Article" in user_message


# ---------------------------------------------------------------------------
# Entity extraction agent
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_extract_entities_includes_user_note_in_prompt():
    """When user_note is provided, it appears in the LLM user prompt."""
    raw_text = "Article about React and TypeScript."
    summary = "This article explains React hooks."
    user_note = "I am building a React component library"

    mock_response = MagicMock()
    mock_response.choices = [MagicMock(
        message=MagicMock(content='{"concepts":[],"tools":["React"],"people":[],"organizations":[],"topics":[]}')  # noqa: E501
    )]

    with patch("app.agents.entities.get_openai_client") as mock_get_client:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get_client.return_value = mock_client

        from app.agents.entities import extract_entities
        await extract_entities(raw_text, summary, user_note=user_note)

        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        user_message = call_kwargs["messages"][1]["content"]
        assert user_note in user_message
        assert summary in user_message


@pytest.mark.asyncio
async def test_extract_entities_works_without_user_note():
    """Without user_note, entity extraction still works (backward compatibility)."""
    raw_text = "Article about React."
    summary = "This is about React."

    mock_response = MagicMock()
    mock_response.choices = [MagicMock(
        message=MagicMock(content='{"concepts":[],"tools":["React"],"people":[],"organizations":[],"topics":[]}')  # noqa: E501
    )]

    with patch("app.agents.entities.get_openai_client") as mock_get_client:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get_client.return_value = mock_client

        from app.agents.entities import extract_entities
        result = await extract_entities(raw_text, summary)

        assert result["tools"] == ["React"]


# ---------------------------------------------------------------------------
# Classifier agent
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_classify_action_type_includes_user_note_in_prompt():
    """When user_note is provided, it appears in the LLM user prompt."""
    summary = "This article explains a new Python testing library."
    entities = {"concepts": ["testing"], "tools": ["pytest"], "people": [], "organizations": [], "topics": []}
    user_note = "I need to write tests for our codebase"

    mock_response = MagicMock()
    mock_response.choices = [MagicMock(
        message=MagicMock(content='{"action_type":"IMPLEMENT","confidence":0.85}')  # noqa: E501
    )]

    with patch("app.agents.classifier.get_openai_client") as mock_get_client:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get_client.return_value = mock_client

        from app.agents.classifier import classify_action_type
        await classify_action_type(summary, entities, user_note=user_note)

        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        user_message = call_kwargs["messages"][1]["content"]
        assert user_note in user_message


@pytest.mark.asyncio
async def test_classify_action_type_works_without_user_note():
    """Without user_note, classification still works (backward compatibility)."""
    summary = "This is about React."
    entities = {"concepts": [], "tools": ["React"], "people": [], "organizations": [], "topics": []}

    mock_response = MagicMock()
    mock_response.choices = [MagicMock(
        message=MagicMock(content='{"action_type":"READ","confidence":0.9}')  # noqa: E501
    )]

    with patch("app.agents.classifier.get_openai_client") as mock_get_client:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        mock_get_client.return_value = mock_client

        from app.agents.classifier import classify_action_type
        result = await classify_action_type(summary, entities)

        assert result == ("READ", 0.9)
