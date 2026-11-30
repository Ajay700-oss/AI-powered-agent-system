"""
Model provider configuration for the AI Procurement Agent.

Environment variables (load from .env):
- GEMINI_API_KEY   : API key for the Main Procurement Agent (Gemini)
- GEMINI_MODEL     : Gemini model name (default: gemini-2.5-flash)
- QWEN_BASE_URL    : Ollama base URL for Supplier Agents (default: http://localhost:11434)
- QWEN_MODEL_NAME  : Qwen model name for Supplier Agents (default: qwen2.5:3b-instruct)

All purchasing decisions must be based on validated application data.
Never hardcode API keys.
"""

import os
from dotenv import load_dotenv
from dataclasses import dataclass

# Load .env if present
load_dotenv()


@dataclass(frozen=True)
class GeminiConfig:
    """Configuration for the Main Procurement Agent (Gemini API)."""
    api_key: str
    model: str

    def validate(self) -> None:
        if not self.api_key or self.api_key == "your_gemini_api_key_here":
            raise ValueError(
                "GEMINI_API_KEY is not set. Get a key from https://aistudio.google.com/app/apikey "
                "and add it to your .env file."
            )


@dataclass(frozen=True)
class QwenConfig:
    """Configuration for Supplier Sub-Agents (local Qwen via Ollama)."""
    base_url: str
    model_name: str

    def validate(self) -> None:
        if not self.base_url:
            raise ValueError("QWEN_BASE_URL is not set.")
        if not self.model_name:
            raise ValueError("QWEN_MODEL_NAME is not set.")


@dataclass(frozen=True)
class ModelConfig:
    """Combined model configuration for the whole application."""
    gemini: GeminiConfig
    qwen: QwenConfig

    def validate(self) -> None:
        self.gemini.validate()
        self.qwen.validate()


def load_model_config() -> ModelConfig:
    """Load model configuration from environment variables.

    Returns:
        ModelConfig with Gemini and Qwen settings.

    Raises:
        ValueError: If required environment variables are missing or invalid.
    """
    gemini = GeminiConfig(
        api_key=os.getenv("GEMINI_API_KEY", ""),
        model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
    )
    qwen = QwenConfig(
        base_url=os.getenv("QWEN_BASE_URL", "http://localhost:11434"),
        model_name=os.getenv("QWEN_MODEL_NAME", "qwen2.5:3b-instruct"),
    )
    config = ModelConfig(gemini=gemini, qwen=qwen)
    config.validate()
    return config
