"""Structured JSONL event log for the coding agent.

Every significant step (tool call, permission decision, approval, validation)
is appended as one JSON object per line to ``events.jsonl`` so runs can be
inspected, replayed, or mined later. Emission never raises: logging must not
break the agent loop.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import EVENTS_LOG_PATH


def emit_event(event_type: str, **fields: Any) -> None:
    """Append one structured event to the JSONL log (best-effort)."""
    record: dict[str, Any] = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "type": event_type,
    }
    record.update(fields)
    try:
        with EVENTS_LOG_PATH.open("a", encoding="utf-8") as log:
            log.write(json.dumps(record, default=str) + "\n")
    except OSError:
        pass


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
