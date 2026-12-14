"""Shared parsing helpers for LLM-proposed tool calls.

The LLM client and the dynamic runtime both normalize raw provider tool calls
into the same shape. Parsing never raises: malformed JSON or non-object
arguments are reported through an error string so the runtime can return a
structured error to the model instead of crashing the agent.
"""

from __future__ import annotations

import json
from typing import Any


def parse_tool_arguments(raw: Any) -> tuple[dict[str, Any], str | None]:
    """Parse tool-call arguments into a dict, returning (arguments, error)."""
    if isinstance(raw, dict):
        return dict(raw), None
    if raw is None or raw == "":
        return {}, None
    if not isinstance(raw, str):
        return {}, "Tool arguments must be a JSON object string."
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {}, f"Malformed JSON arguments: {exc.msg}"
    if not isinstance(value, dict):
        return {}, "Tool arguments must decode to a JSON object."
    return value, None


def normalize_raw_arguments(raw: Any) -> str:
    """Return the JSON-text form of raw arguments for assistant messages."""
    if raw is None or raw == "":
        return "{}"
    if isinstance(raw, str):
        return raw
    try:
        return json.dumps(raw, default=str)
    except TypeError, ValueError:
        return "{}"
