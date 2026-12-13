"""Configuration and environment variable loading for the coding agent."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables from .env file in the project root.
load_dotenv()

GROQ_API_KEY: str | None = os.getenv("GROQ_API_KEY")
TAVILY_API_KEY: str | None = os.getenv("TAVILY_API_KEY")

# LLM model to use with Groq.
GROQ_MODEL: str = "openai/gpt-oss-120b"

# Maximum number of fix-and-validate retry attempts.
MAX_RETRIES: int = 5

# Project root directory (parent of the src folder).
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent.parent

# Plain-text Markdown log containing LLM prompts and responses.
RESPONSE_LOG_PATH: Path = PROJECT_ROOT / "response.md"


def validate_config() -> list[str]:
    """Return a list of missing required configuration values."""
    missing: list[str] = []
    if not GROQ_API_KEY:
        missing.append("GROQ_API_KEY")
    if not TAVILY_API_KEY:
        missing.append("TAVILY_API_KEY")
    return missing
