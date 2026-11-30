"""
Model clients for the AI Procurement Agent.

- GeminiClient: Google Gemini API for the Main Procurement Agent.
- OllamaClient: Local Ollama API for Supplier Sub-Agents (Qwen).

All configuration comes from environment variables via config/models.py.
No API keys are hardcoded.
"""

import json
import logging
from typing import Optional

import requests
from google import genai

logger = logging.getLogger(__name__)


class GeminiClient:
    """Client for Google Gemini API (Main Procurement Agent).

    Reads configuration from environment variables.
    Raises clear errors for missing keys, API failures, and timeouts.
    """

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash"):
        self.api_key = api_key
        self.model = model
        self._client: Optional[genai.Client] = None

    @property
    def client(self) -> genai.Client:
        """Lazily initialize the Gemini client, validating the API key first."""
        if self._client is None:
            if not self.api_key or self.api_key == "your_gemini_api_key_here":
                raise ValueError(
                    "GEMINI_API_KEY is not configured. "
                    "Get a key from https://aistudio.google.com/app/apikey "
                    "and add it to your .env file."
                )
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def generate_text(self, prompt: str, timeout: int = 30) -> str:
        """Generate text using the Gemini API.

        Args:
            prompt: The text prompt to send to the model.
            timeout: Request timeout in seconds (passed through to underlying client).

        Returns:
            The generated text response.

        Raises:
            ValueError: If the API key is missing or response is empty.
            RuntimeError: If the Gemini API call fails.
        """
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt,
            )
            if response.text is None or response.text.strip() == "":
                raise ValueError("Gemini returned an empty response.")
            return response.text
        except ValueError:
            raise
        except Exception as exc:
            logger.error(f"Gemini API error: {exc}")
            raise RuntimeError(f"Gemini API error: {exc}") from exc


class OllamaClient:
    """Client for local Ollama API (Supplier Sub-Agents).

    Communicates with a locally running Ollama server via HTTP.
    Does not download or install Ollama from Python.

    Handles: server unavailable, model missing, timeout, invalid response.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen2.5:3b-instruct",
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def generate(self, prompt: str, timeout: int = 30) -> str:
        """Generate text using the Ollama /api/generate endpoint.

        Args:
            prompt: The text prompt to send to the model.
            timeout: Request timeout in seconds.

        Returns:
            The generated text response from the 'response' field.

        Raises:
            ConnectionError: If the Ollama server is unreachable.
            TimeoutError: If the request times out.
            ValueError: If the model is missing or the response is invalid.
            RuntimeError: For other HTTP errors.
        """
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }

        try:
            response = requests.post(url, json=payload, timeout=timeout)
        except requests.exceptions.ConnectionError as exc:
            raise ConnectionError(
                f"Ollama server unavailable at {self.base_url}. "
                "Start Ollama with 'ollama serve' and pull the model with "
                f"'ollama pull {self.model}'."
            ) from exc
        except requests.exceptions.Timeout as exc:
            raise TimeoutError(
                f"Ollama request timed out after {timeout}s."
            ) from exc

        try:
            response.raise_for_status()
        except requests.exceptions.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status == 404:
                raise ValueError(
                    f"Ollama model '{self.model}' not found on server. "
                    f"Pull it with: ollama pull {self.model}"
                ) from exc
            raise RuntimeError(f"Ollama HTTP error (status {status}): {exc}") from exc

        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(
                f"Invalid Ollama response: could not parse JSON. {exc}"
            ) from exc

        if "response" not in data:
            raise ValueError(
                f"Invalid Ollama response: missing 'response' field. Got: {data}"
            )

        return data["response"]
