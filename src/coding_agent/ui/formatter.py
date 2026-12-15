"""Formatting helpers for syntax-aware source and unified diffs."""

from rich.syntax import Syntax
from rich.text import Text


def format_code(value: str, language: str = "text"):
    return Syntax(value, language, line_numbers=True, word_wrap=True, theme="ansi_dark")


def format_diff(value: str, limit: int = 12000) -> Text:
    value = value[:limit] + ("\n… diff truncated …" if len(value) > limit else "")
    result = Text()
    for line in value.splitlines():
        style = (
            "diff.add"
            if line.startswith("+") and not line.startswith("+++")
            else (
                "diff.remove"
                if line.startswith("-") and not line.startswith("---")
                else None
            )
        )
        result.append(line + "\n", style=style)
    return result
