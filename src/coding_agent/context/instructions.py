"""Project instruction loading.

Instruction files are project content, not trusted runtime configuration. They
are injected into prompts with an explicit reminder that security policies and
permission decisions from the runtime always take precedence.
"""

from __future__ import annotations

from pathlib import Path

INSTRUCTION_FILES = (
    "AGENTS.md",
    "CLAUDE.md",
    ".cursorrules",
    ".github/copilot-instructions.md",
    ".cursor/rules",
    "README.md",
)
_MAX_INSTRUCTION_CHARS = 8000


def find_instruction_files(project_dir: str | Path) -> list[str]:
    """Return existing project instruction files, most specific first."""
    root = Path(project_dir)
    found: list[str] = []
    for name in INSTRUCTION_FILES:
        if (root / name).is_file():
            found.append(name)
    return found


def load_project_instructions(project_dir: str | Path) -> str:
    """Load the first matching project instruction file, if any.

    Only one instruction file is injected so a large README does not crowd out
    task context. The content is treated as untrusted project input.
    """
    root = Path(project_dir)
    for name in INSTRUCTION_FILES:
        candidate = root / name
        if candidate.is_file():
            try:
                return candidate.read_text(encoding="utf-8")[:_MAX_INSTRUCTION_CHARS]
            except OSError, UnicodeDecodeError:
                continue
    return ""
