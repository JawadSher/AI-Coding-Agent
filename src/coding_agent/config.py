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
GROQ_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Maximum number of fix-and-validate retry attempts.
MAX_RETRIES: int = 5

# Project root directory (parent of the src folder).
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent.parent

# Plain-text Markdown log containing LLM prompts and responses.
RESPONSE_LOG_PATH: Path = PROJECT_ROOT / "response.md"

# Structured JSONL event log (one JSON object per line).
EVENTS_LOG_PATH: Path = PROJECT_ROOT / "events.jsonl"

# Permission mode: ask (prompt per side-effecting stage) | auto (allow all
# except destructive/denied) | readonly (deny all side effects).
PERMISSION_MODE: str = os.getenv("CODING_AGENT_PERMISSION_MODE", "ask").strip().lower()

# Enable the bounded agent tool-loop node (LLM-driven read-only tool use).
AGENT_LOOP_ENABLED: bool = os.getenv(
    "CODING_AGENT_AGENT_LOOP", "1"
).strip().lower() not in {
    "0",
    "false",
    "no",
    "off",
}

# Maximum tool-loop iterations per task.
AGENT_LOOP_MAX_STEPS: int = 8

# Approximate token budget for assembled LLM context (chars / 4).
CONTEXT_TOKEN_BUDGET: int = 24000

# LLM request retry policy (transient failures only).
LLM_MAX_RETRIES: int = 3
LLM_RETRY_BASE_DELAY: float = 1.0


def validate_config() -> list[str]:
    """Return a list of missing required configuration values."""
    missing: list[str] = []
    if not GROQ_API_KEY:
        missing.append("GROQ_API_KEY")
    if not TAVILY_API_KEY:
        missing.append("TAVILY_API_KEY")
    return missing
