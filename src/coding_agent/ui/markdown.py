"""Lightweight Markdown styling for assistant text.

Only styles are added: the visible characters stay exactly as the model wrote
them, so logs, tests, and copied output remain faithful.
"""

from __future__ import annotations

import re

from rich.text import Text

_INLINE = re.compile(r"(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)")


def _inline(value: str) -> Text:
    text = Text()
    position = 0
    for match in _INLINE.finditer(value):
        text.append(value[position : match.start()])
        token = match.group(0)
        if token.startswith("`"):
            text.append(token, style="success")
        elif token.startswith("**"):
            text.append(token, style="primary")
        else:
            text.append(token, style="italic")
        position = match.end()
    text.append(value[position:])
    return text


def style_markdown(value: str) -> Text:
    """Colorize headings, bullets, inline code, and emphasis in-place."""
    text = Text(style="assistant")
    in_fence = False
    for index, line in enumerate(value.splitlines()):
        if index:
            text.append("\n")
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            text.append(line, style="muted")
            continue
        if in_fence:
            text.append(line, style="muted")
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            style = "warning" if len(heading.group(1)) <= 2 else "tool"
            text.append(heading.group(1) + " ", style="muted")
            text.append(heading.group(2), style=style)
            continue
        bullet = re.match(r"^(\s*)([-*+])\s+(.*)$", line)
        if bullet:
            text.append(bullet.group(1))
            text.append(bullet.group(2) + " ", style="warning")
            text.append_text(_inline(bullet.group(3)))
            continue
        numbered = re.match(r"^(\s*)(\d+[.)])\s+(.*)$", line)
        if numbered:
            text.append(numbered.group(1))
            text.append(numbered.group(2) + " ", style="info")
            text.append_text(_inline(numbered.group(3)))
            continue
        if line.startswith(">"):
            text.append(line, style="muted")
            continue
        text.append_text(_inline(line))
    return text
