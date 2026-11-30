"""
Unit tests for model clients (GeminiClient and OllamaClient).

Tests use mocked responses — no API keys, internet access, or running
Ollama server required.
"""

import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from agents.model_clients import GeminiClient, OllamaClient


class TestGeminiClient(unittest.TestCase):
    """Tests for the GeminiClient (Main Procurement Agent model)."""

    def test_missing_api_key_raises_value_error(self):
        """GeminiClient should raise ValueError when no API key is provided."""
        client = GeminiClient(api_key="", model="gemini-2.5-flash")
        with self.assertRaises(ValueError) as ctx:
            client.generate_text("Hello")
        self.assertIn("GEMINI_API_KEY", str(ctx.exception))

    def test_placeholder_api_key_raises_value_error(self):
        """GeminiClient should raise ValueError for the placeholder key."""
        client = GeminiClient(
            api_key="your_gemini_api_key_here", model="gemini-2.5-flash"
        )
        with self.assertRaises(ValueError):
            client.generate_text("Hello")

    def test_successful_generation(self):
        """GeminiClient should return text from a mocked successful response."""
        with patch("agents.model_clients.genai.Client") as mock_client_class:
            mock_client = MagicMock()
            mock_response = MagicMock()
            mock_response.text = "I need 500 kg of plywood within 7 days."
            mock_client.models.generate_content.return_value = mock_response
            mock_client_class.return_value = mock_client

            client = GeminiClient(api_key="test-key", model="gemini-2.5-flash")
            result = client.generate_text("Parse this request")

            self.assertEqual(result, "I need 500 kg of plywood within 7 days.")
            mock_client.models.generate_content.assert_called_once()

    def test_api_error_raises_runtime_error(self):
        """GeminiClient should raise RuntimeError when the API fails."""
        with patch("agents.model_clients.genai.Client") as mock_client_class:
            mock_client = MagicMock()
            mock_client.models.generate_content.side_effect = Exception(
                "API rate limit exceeded"
            )
            mock_client_class.return_value = mock_client

            client = GeminiClient(api_key="test-key", model="gemini-2.5-flash")
            with self.assertRaises(RuntimeError):
                client.generate_text("Parse this request")

    def test_empty_response_raises_value_error(self):
        """GeminiClient should raise ValueError for an empty response."""
        with patch("agents.model_clients.genai.Client") as mock_client_class:
            mock_client = MagicMock()
            mock_response = MagicMock()
            mock_response.text = ""
            mock_client.models.generate_content.return_value = mock_response
            mock_client_class.return_value = mock_client

            client = GeminiClient(api_key="test-key", model="gemini-2.5-flash")
            with self.assertRaises(ValueError):
                client.generate_text("Parse this request")


class TestOllamaClient(unittest.TestCase):
    """Tests for the OllamaClient (Supplier Agents model)."""

    def test_server_unavailable_raises_connection_error(self):
        """OllamaClient should raise ConnectionError when the server is down."""
        with patch("agents.model_clients.requests.post") as mock_post:
            mock_post.side_effect = ConnectionError("Connection refused")

            client = OllamaClient(
                base_url="http://localhost:11434", model="qwen2.5:3b-instruct"
            )
            with self.assertRaises(ConnectionError):
                client.generate("Hello")

    def test_timeout_raises_timeout_error(self):
        """OllamaClient should raise TimeoutError when the request times out."""
        with patch("agents.model_clients.requests.post") as mock_post:
            import requests

            mock_post.side_effect = requests.exceptions.Timeout("Read timed out")

            client = OllamaClient(
                base_url="http://localhost:11434", model="qwen2.5:3b-instruct"
            )
            with self.assertRaises(TimeoutError):
                client.generate("Hello")

    def test_model_not_found_raises_value_error(self):
        """OllamaClient should raise ValueError when the model is not found (404)."""
        import requests

        with patch("agents.model_clients.requests.post") as mock_post:
            mock_response = MagicMock()
            mock_response.status_code = 404
            http_error = requests.exceptions.HTTPError("404 Client Error")
            http_error.response = mock_response
            mock_response.raise_for_status.side_effect = http_error
            mock_post.return_value = mock_response

            client = OllamaClient(
                base_url="http://localhost:11434", model="qwen2.5:3b-instruct"
            )
            with self.assertRaises(ValueError):
                client.generate("Hello")

    def test_invalid_json_response_raises_value_error(self):
        """OllamaClient should raise ValueError for non-JSON responses."""
        with patch("agents.model_clients.requests.post") as mock_post:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.side_effect = json.JSONDecodeError("Invalid", "", 0)
            mock_post.return_value = mock_response

            client = OllamaClient(
                base_url="http://localhost:11434", model="qwen2.5:3b-instruct"
            )
            with self.assertRaises(ValueError):
                client.generate("Hello")

    def test_missing_response_field_raises_value_error(self):
        """OllamaClient should raise ValueError when 'response' field is missing."""
        with patch("agents.model_clients.requests.post") as mock_post:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {"error": "model not loaded"}
            mock_post.return_value = mock_response

            client = OllamaClient(
                base_url="http://localhost:11434", model="qwen2.5:3b-instruct"
            )
            with self.assertRaises(ValueError):
                client.generate("Hello")

    def test_successful_generation(self):
        """OllamaClient should return text from a mocked successful response."""
        with patch("agents.model_clients.requests.post") as mock_post:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "response": "We can supply 500 kg of plywood at ₹1650 per sheet.",
            }
            mock_post.return_value = mock_response

            client = OllamaClient(
                base_url="http://localhost:11434", model="qwen2.5:3b-instruct"
            )
            result = client.generate("Quote for plywood")

            self.assertEqual(
                result, "We can supply 500 kg of plywood at ₹1650 per sheet."
            )

    def test_request_includes_model_and_stream_false(self):
        """OllamaClient should send the correct model and stream=False in payload."""
        with patch("agents.model_clients.requests.post") as mock_post:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {"response": "OK"}
            mock_post.return_value = mock_response

            client = OllamaClient(
                base_url="http://localhost:11434", model="qwen2.5:3b-instruct"
            )
            client.generate("Hello")

            # Verify the payload sent to Ollama
            call_args = mock_post.call_args
            payload = call_args[1]["json"]
            self.assertEqual(payload["model"], "qwen2.5:3b-instruct")
            self.assertEqual(payload["stream"], False)
            self.assertEqual(payload["prompt"], "Hello")
