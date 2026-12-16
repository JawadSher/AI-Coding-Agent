"""Live terminal activity spinner and a collapsible thinking drawer.

The spinner is a one-line, in-place animation shown while a slow LLM or tool
call is running. Model reasoning is collected by :class:`ThinkingDrawer`,
summarized as a single titled line by default, and can be expanded later with
the ``/thinking`` command.
"""

from __future__ import annotations

import sys
import threading
import time

from rich.text import Text

from .components import glyph
from .console import console

_SPINNER_UNICODE = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
_SPINNER_ASCII = "|/-\\"

_expanded = False
_last_thinking: "ThinkingDrawer | None" = None


def _spinner_frames() -> str:
    return glyph(_SPINNER_UNICODE, _SPINNER_ASCII)


class Activity:
    """Animated one-line status shown while a slow call is running."""

    def __init__(self, label: str = "Thinking", detail: str = "") -> None:
        self.label = label
        self.detail = detail
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._enabled = bool(console.is_terminal)

    def update(self, *, label: str | None = None, detail: str | None = None) -> None:
        with self._lock:
            if label is not None:
                self.label = label
            if detail is not None:
                self.detail = detail

    def _line(self, frame: str) -> str:
        with self._lock:
            detail = f"  {self.detail}" if self.detail else ""
            return f"{frame} {self.label}…{detail}"

    def _spin(self) -> None:
        frames = _spinner_frames()
        index = 0
        while not self._stop.wait(0.1):
            sys.stdout.write("\r\x1b[K" + self._line(frames[index % len(frames)]))
            sys.stdout.flush()
            index += 1

    def __enter__(self) -> "Activity":
        if self._enabled and self._thread is None:
            self._thread = threading.Thread(target=self._spin, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        if self._thread is None or self._stop.is_set():
            return
        self._stop.set()
        self._thread.join(timeout=0.5)
        sys.stdout.write("\r\x1b[K")
        sys.stdout.flush()


def activity(label: str = "Thinking", detail: str = "") -> Activity:
    """Return a context manager that animates a status line on real terminals."""
    return Activity(label, detail)


class ThinkingDrawer:
    """Collect streamed model reasoning and render it collapsed or expanded."""

    def __init__(self, title_hint: str = "Thinking") -> None:
        self.title_hint = title_hint
        self._chunks: list[str] = []
        self.started = time.monotonic()

    def add(self, chunk: str) -> None:
        if chunk:
            self._chunks.append(chunk)

    @property
    def text(self) -> str:
        return "".join(self._chunks).strip()

    def title(self) -> str:
        for line in self.text.splitlines():
            cleaned = line.strip().lstrip("#>*- ").strip()
            if cleaned:
                return cleaned[:72]
        return self.title_hint

    def elapsed(self) -> int:
        return max(1, round(time.monotonic() - self.started))

    def render(self, *, expanded: bool | None = None) -> None:
        """Print the drawer line, or its full contents when expanded."""
        global _last_thinking
        _last_thinking = self
        if not self.text:
            return
        show = _expanded if expanded is None else expanded
        header = (
            f"{glyph('▾', 'v')} Thinking · {self.title()} · {self.elapsed()}s"
            if show
            else f"{glyph('▸', '>')} Thinking · {self.title()} · {self.elapsed()}s "
            "· /thinking to expand"
        )
        console.print(Text(header, style="muted"))
        if show:
            for line in self.text.splitlines():
                console.print(Text(f"  {line}", style="dim"))


def toggle_thinking(argument: str = "") -> bool:
    """Toggle the thinking drawer; ``on``/``off`` force a state."""
    global _expanded
    value = argument.strip().lower()
    if value in {"on", "show", "expand", "open"}:
        _expanded = True
    elif value in {"off", "hide", "collapse", "close"}:
        _expanded = False
    else:
        _expanded = not _expanded
    if _expanded and _last_thinking is not None and _last_thinking.text:
        _last_thinking.render(expanded=True)
    elif not _expanded:
        console.print(Text("Model thinking is now collapsed.", style="muted"))
    return _expanded


def thinking_expanded() -> bool:
    return _expanded


def reset_thinking() -> None:
    """Forget the previous drawer at the start of a new task."""
    global _last_thinking
    _last_thinking = None
