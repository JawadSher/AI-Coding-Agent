"""Context assembly for LLM prompts.

Builds a token-budgeted context block from:
- project instruction files (AGENTS.md / CLAUDE.md / .cursorrules / README.md),
- ``@path`` mentions in the user request (files or folders),
- the rolling task summary and gathered project info.

This mirrors how OpenCode/VS Code inject workspace instructions and referenced
files, while keeping prompts bounded so large projects don't blow the budget.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .config import CONTEXT_TOKEN_BUDGET
from .tools import file_ops, project

INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", ".cursorrules", "README.md")
_MENTION_RE = re.compile(r"@([^\s\"'<>]+)")
_MAX_MENTION_CHARS = 12000
_MAX_INSTRUCTION_CHARS = 8000


def estimate_tokens(text: str) -> int:
    """Rough token estimate (about 4 characters per token)."""
    return max(1, len(text) // 4)


def truncate_to_budget(text: str, max_tokens: int) -> str:
    """Truncate text to an approximate token budget, marking the cut."""
    max_chars = max_tokens * 4
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "\n... [truncated to fit context budget]"


def load_project_instructions(project_dir: str | Path) -> str:
    """Load the first matching project instruction file, if any."""
    root = Path(project_dir)
    for name in INSTRUCTION_FILES:
        candidate = root / name
        if candidate.is_file():
            try:
                return candidate.read_text(encoding="utf-8")[:_MAX_INSTRUCTION_CHARS]
            except OSError, UnicodeDecodeError:
                continue
    return ""


def extract_mentions(text: str) -> list[str]:
    """Extract ``@path`` mentions from a user request."""
    mentions: list[str] = []
    for match in _MENTION_RE.findall(text or ""):
        cleaned = match.strip().strip("\"'").rstrip(".,;:")
        if cleaned and cleaned not in mentions:
            mentions.append(cleaned)
    return mentions


def resolve_mentions(text: str, project_dir: str | Path) -> list[dict[str, Any]]:
    """Resolve ``@mentions`` to file contents or directory listings."""
    root = Path(project_dir)
    resolved: list[dict[str, Any]] = []
    for mention in extract_mentions(text):
        candidate = Path(mention)
        if not candidate.is_absolute():
            candidate = root / candidate
        candidate = candidate.resolve()
        if candidate.is_file():
            result = file_ops.read_file(candidate)
            if not result.get("error"):
                resolved.append(
                    {
                        "path": str(candidate),
                        "kind": "file",
                        "content": result["content"][:_MAX_MENTION_CHARS],
                    }
                )
        elif candidate.is_dir():
            listing = project.list_directory(candidate)
            if not listing.get("error"):
                entries = "\n".join(
                    f"- {entry['name']} ({entry['type']})"
                    for entry in listing.get("entries", [])
                )
                resolved.append(
                    {"path": str(candidate), "kind": "directory", "content": entries}
                )
    return resolved


def build_context(
    *,
    project_dir: str | Path,
    user_request: str,
    task_summary: str = "",
    target_file: str | None = None,
    target_content: str = "",
    config_files: dict[str, Any] | None = None,
    research_results: list[str] | None = None,
    max_tokens: int = CONTEXT_TOKEN_BUDGET,
) -> str:
    """Assemble a bounded context block for an LLM prompt."""
    sections: list[str] = []

    instructions = load_project_instructions(project_dir)
    if instructions:
        sections.append(f"## Project instructions\n{instructions}")

    mentions = resolve_mentions(user_request, project_dir)
    if mentions:
        blocks = []
        for mention in mentions:
            blocks.append(
                f"### @{mention['path']} ({mention['kind']})\n{mention['content']}"
            )
        sections.append("## Referenced files (@mentions)\n" + "\n\n".join(blocks))

    if task_summary:
        sections.append(f"## Task summary (work already completed)\n{task_summary}")

    if target_file:
        sections.append(f"## Target file\n{target_file}")
    if target_content:
        sections.append(f"## Target file content\n{target_content}")

    if config_files:
        rendered = "\n\n".join(
            f"### {name}\n{content}" for name, content in config_files.items()
        )
        sections.append(f"## Project configuration\n{rendered}")

    if research_results:
        sections.append("## Research results\n" + "\n".join(research_results))

    return truncate_to_budget("\n\n".join(sections), max_tokens)
