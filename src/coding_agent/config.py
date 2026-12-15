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

# Debug mode: emit extra observable decision metadata (offered tools, selected
# tool arguments summary, permission inputs). It never records claimed model
# "reasoning" and never logs secrets or file contents.
DEBUG_MODE: bool = os.getenv("CODING_AGENT_DEBUG", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# Permission mode: ask (prompt per side-effecting stage) | auto (allow all
# except destructive/denied) | readonly (deny all side effects).
PERMISSION_MODE: str = os.getenv("CODING_AGENT_PERMISSION_MODE", "ask").strip().lower()

# Agent operating mode: build | plan | explore | review. Modes control which
# tools are available and which operations are permitted at all; write access
# in build mode still follows PERMISSION_MODE and the permission rules.
AGENT_MODE: str = os.getenv("CODING_AGENT_MODE", "build").strip().lower()

# Secret-file policy: deny (default) | ask | allow. This is a separate policy
# from the permission mode so secret access must be authorized explicitly.
PERMISSION_SECRET_POLICY: str = (
    os.getenv("CODING_AGENT_SECRET_FILE_POLICY", "deny").strip().lower()
)

# Optional JSON file containing saved per-tool permission decisions, for
# example {"tool_decisions": {"replace_text": "allow"}}. No file is written
# unless the caller explicitly saves a rule.
_permission_rules_env = os.getenv("CODING_AGENT_PERMISSION_RULES_PATH", "").strip()
PERMISSION_RULES_PATH: Path | None = (
    Path(_permission_rules_env).expanduser() if _permission_rules_env else None
)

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
AGENT_LOOP_MAX_STEPS: int = int(os.getenv("CODING_AGENT_MAX_STEPS", "8"))

# Maximum number of tool calls the runtime will execute from a single LLM
# response. Extra calls are answered with a structured error so the model can
# re-plan instead of flooding the runtime.
AGENT_LOOP_MAX_TOOL_CALLS: int = int(os.getenv("CODING_AGENT_MAX_TOOL_CALLS", "6"))

# Stop the loop when the exact same tool call repeats this many times.
AGENT_LOOP_MAX_REPEATED_CALLS: int = int(
    os.getenv("CODING_AGENT_MAX_REPEATED_CALLS", "3")
)

# Maximum size of one tool result returned to the LLM (characters).
TOOL_OUTPUT_MAX_CHARS: int = int(
    os.getenv("CODING_AGENT_TOOL_OUTPUT_MAX_CHARS", "8000")
)

# Timeout for read-only tool execution (seconds). Command tools enforce their
# own subprocess timeout.
TOOL_TIMEOUT_SECONDS: int = int(os.getenv("CODING_AGENT_TOOL_TIMEOUT", "120"))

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
