"""
tests/test_agents/test_genai_client.py
======================================
TDD RED phase: Test that get_genai_client() returns a google.genai.Client instance.
"""

from unittest.mock import MagicMock, patch

import pytest


def test_get_genai_client_returns_client_instance():
    """get_genai_client() should construct and return a genai.Client."""
    mock_client = MagicMock()

    with patch("app.agents.client.genai") as mock_genai_module:
        mock_genai_module.Client.return_value = mock_client

        from app.agents.client import get_genai_client
        result = get_genai_client()

        mock_genai_module.Client.assert_called_once()
        assert result is mock_client
