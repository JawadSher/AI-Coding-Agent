"""Structured JSONL event log with session IDs, redaction, and debug mode.

Every significant step (user request, project context, LLM request/response,
tool selection, argument validation, permission decision, approval, execution,
validation, retry, completion) is appended as one JSON object per line to
``events.jsonl`` so runs can be inspected, replayed, or mined later.

Two rules shape this module:

- **Observable facts only.** We log what happened (tool offered, arguments
  validated, rule that decided a call, duration, status), never a model's
  explanation of why it did something as if that were its internal reasoning.
- **No secrets, no file contents.** Field names that look secret are redacted,
  API-key-like values are scrubbed, and long values are truncated. Callers must
  still avoid passing file bodies or environment dumps.

``emit_debug`` writes extra decision metadata only when ``CODING_AGENT_DEBUG``
is enabled. Emission never raises: logging must not break the agent loop.
"""

from __future__ import annotations

import json
import re
from contextvars import ContextVar, Token
from datetime import datetime
from pathlib import Path
from typing import Any

from . import config
from .config import DEBUG_MODE, EVENTS_LOG_PATH

_SESSION_ID: ContextVar[str | None] = ContextVar(
    "coding_agent_session_id", default=None
)
_MAX_FIELD_CHARS = 4000

_SECRET_KEY_NAMES = {
    "api_key",
    "apikey",
    "key",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "client_secret",
    "password",
    "passwd",
    "authorization",
    "auth",
    "credential",
    "credentials",
    "private_key",
    "env",
    "environment",
    "environ",
}

_SECRET_PATTERNS = (
    re.compile(r"\b(?:gsk|sk|tvly|xox[baprs])[-_][A-Za-z0-9][A-Za-z0-9._-]{6,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{6,}"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|token|password|secret)\s*[:=]\s*['\"]?" r"[^\s'\"]{4,}"
    ),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)


def set_session_id(session_id: str | None) -> Token[str | None]:
    """Make ``session_id`` the active session for events in this context."""
    return _SESSION_ID.set(session_id)


def reset_session_id(token: Token[str | None]) -> None:
    """Restore the previous session ID after :func:`set_session_id`."""
    _SESSION_ID.reset(token)


def current_session_id() -> str | None:
    """Return the active session ID, if any."""
    return _SESSION_ID.get()


def _is_secret_key(name: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if normalized in _SECRET_KEY_NAMES:
        return True
    return normalized.endswith(
        ("_key", "_token", "_secret", "_password", "_credential")
    )


def _known_secrets() -> tuple[str, ...]:
    values = (config.GROQ_API_KEY, config.TAVILY_API_KEY)
    return tuple(
        value for value in values if isinstance(value, str) and len(value) >= 8
    )


def _redact_text(text: str) -> str:
    for secret in _known_secrets():
        text = text.replace(secret, "[REDACTED]")
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    if len(text) > _MAX_FIELD_CHARS:
        text = text[:_MAX_FIELD_CHARS] + "... [truncated]"
    return text


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): ("[REDACTED]" if _is_secret_key(str(key)) else _redact(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _redact_text(value)
    return value


def emit_event(event_type: str, **fields: Any) -> None:
    """Append one structured event to the JSONL log (best-effort)."""
    record: dict[str, Any] = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "type": event_type,
    }
    session_id = _SESSION_ID.get()
    if session_id:
        record["session_id"] = session_id
    record.update(_redact(fields))
    try:
        with EVENTS_LOG_PATH.open("a", encoding="utf-8") as log:
            log.write(json.dumps(record, default=str) + "\n")
    except OSError:
        pass


def emit_debug(event_type: str, **fields: Any) -> None:
    """Emit ``debug.<event_type>`` metadata only when debug mode is enabled."""
    if not DEBUG_MODE:
        return
    emit_event(f"debug.{event_type}", **fields)


def reset_events() -> None:
    """Clear the event log at the start of a new task (best-effort)."""
    try:
        EVENTS_LOG_PATH.write_text("", encoding="utf-8")
    except OSError:
        pass


def read_events(path: Path | None = None) -> list[dict[str, Any]]:
    """Read all events from the log (empty list when unavailable)."""
    log_path = path or EVENTS_LOG_PATH
    try:
        lines = log_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    events: list[dict[str, Any]] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


__all__ = [
    "current_session_id",
    "emit_debug",
    "emit_event",
    "read_events",
    "reset_events",
    "reset_session_id",
    "set_session_id",
]
