"""Markdown logging for prompts and responses produced by the coding agent."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .config import RESPONSE_LOG_PATH


def reset_response_log(title: str = "AI Coding Agent LLM Responses") -> None:
    """Clear the response log and write a run header."""
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    RESPONSE_LOG_PATH.write_text(
        f"# {title}\n\nRun started: `{timestamp}`\n\n",
        encoding="utf-8",
    )


def append_response(
    section: str, messages: list[dict[str, str]], response: str
) -> None:
    """Append an LLM exchange to the response Markdown file."""
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")

    prompt_text = "\n\n".join(
        f"**{message.get('role', 'unknown').upper()}**\n\n"
        f"{message.get('content', '')}"
        for message in messages
    )

    with RESPONSE_LOG_PATH.open("a", encoding="utf-8") as log:
        log.write(f"## {section}\n\n")
        log.write(f"Timestamp: `{timestamp}`\n\n")
        log.write("### Prompt\n\n")
        log.write(prompt_text)
        log.write("\n\n### Response\n\n")
        log.write(response or "(empty response)")
        log.write("\n\n---\n\n")


def start_streamed_response(
    section: str,
    messages: list[dict[str, str]],
) -> None:
    """Write an exchange header before streaming the response."""
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    prompt_text = "\n\n".join(
        f"**{message.get('role', 'unknown').upper()}**\n\n"
        f"{message.get('content', '')}"
        for message in messages
    )

    with RESPONSE_LOG_PATH.open("a", encoding="utf-8") as log:
        log.write(f"## {section}\n\n")
        log.write(f"Timestamp: `{timestamp}`\n\n")
        log.write("### Prompt\n\n")
        log.write(prompt_text)
        log.write("\n\n### Response\n\n")


def append_stream_chunk(chunk: str) -> None:
    """Append one streamed response chunk to response.md."""
    if not chunk:
        return
    with RESPONSE_LOG_PATH.open("a", encoding="utf-8") as log:
        log.write(chunk)


def finish_streamed_response() -> None:
    """Finish a streamed response section."""
    with RESPONSE_LOG_PATH.open("a", encoding="utf-8") as log:
        log.write("\n\n---\n\n")


def append_reasoning(section: str, reasoning: str) -> None:
    """Append model reasoning separately from the visible response."""
    if not reasoning.strip():
        return
    with RESPONSE_LOG_PATH.open("a", encoding="utf-8") as log:
        log.write(f"### Model reasoning ({section})\n\n")
        log.write(reasoning.strip())
        log.write("\n\n")
