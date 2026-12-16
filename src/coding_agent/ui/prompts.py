"""Interactive input, framed prompt, and slash-command parsing.

The prompt mirrors opencode's composer: a ``┃`` left rail with the active
agent and model, a placeholder on the empty line, a muted hint row, and slash
command completion. Non-TTY sessions keep a plain ``input()`` fallback.
"""

import builtins
import sys
from dataclasses import dataclass

from rich.text import Text

from .console import console
from ..config import GROQ_MODEL, PERMISSION_MODE
from .theme_manager import theme_manager

try:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import Completer, Completion
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.styles import Style
except ImportError:  # pragma: no cover
    PromptSession = FileHistory = KeyBindings = Keys = Style = None
    Completer = Completion = None

_session = None
_mode = "build"
_mode_overridden = False
_EMPTY_LABELS = {"", "›"}

COMMANDS = (
    "/help",
    "/theme",
    "/mode",
    "/thinking",
    "/status",
    "/clear",
    "/exit",
)


class _SlashCommandCompleter(Completer):  # type: ignore[misc]
    """Complete slash commands while the composer starts with ``/``."""

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/") or " " in text:
            return
        for command in COMMANDS:
            if command.startswith(text):
                yield Completion(command, start_position=-len(text))


def _prompt_toolbar():
    return [
        ("class:toolbar.mode", f" {_mode.capitalize()} "),
        ("class:toolbar.model", f" {GROQ_MODEL}  {PERMISSION_MODE.upper()} "),
        ("class:toolbar.hint", " ctrl+enter newline  enter send  /help "),
    ]


def _prompt_style():
    return Style.from_dict(
        {
            "prompt": "#eeeeee",
            "prompt.mode": "bold #eeeeee",
            "prompt.meta": "#808080",
            "prompt.border": "#484848",
            "prompt.permission": "#f5a742",
            "prompt.danger": "#ef6c6c",
            "prompt.input": "bold #eeeeee",
            "placeholder": "#606060",
            "bottom-toolbar": "bg:#101010 #808080",
            "toolbar.mode": "bg:#f5a742 #101010 bold",
            "toolbar.model": "#b0b0b0",
            "toolbar.hint": "#606060",
            "completion-menu.completion": "bg:#202020 #b0b0b0",
            "completion-menu.completion.current": "bg:#303030 #ffffff",
        }
    )


def _prompt_message(message: str, kind: str = "input"):
    """Build the composer text: a framed meta line or a framed question."""
    label = message.strip()
    if kind in {"approval", "danger"}:
        rail = "prompt.danger" if kind == "danger" else "prompt.permission"
        return [
            (f"class:{rail}", "┃"),
            ("class:prompt", f" {label}"),
            ("", "\n"),
            (f"class:{rail}", "┃"),
            ("class:prompt.input", " › "),
        ]
    if label and label not in _EMPTY_LABELS:
        return [("class:prompt.border", "┃"), ("class:prompt", f" {label} ")]
    return [
        ("class:prompt.border", "┃"),
        ("class:prompt.mode", f" {_mode.capitalize()} "),
        ("class:prompt.meta", f" {GROQ_MODEL} "),
        ("", "\n"),
        ("class:prompt.border", "┃"),
        ("class:prompt", " "),
    ]


def _prompt_continuation(width, line_number, is_soft_wrap):
    return [("class:prompt.border", "┃"), ("class:prompt", " " * max(1, width - 1))]


def _prompt_placeholder(message: str):
    if message.strip() in _EMPTY_LABELS:
        return "Ask anything…  (/help for commands)"
    return None


def _multiline_key_bindings():
    """Bind terminal Ctrl+Enter (Control-J/LF) to insert a newline."""
    if KeyBindings is None:
        return None
    bindings = KeyBindings()

    @bindings.add(Keys.ControlJ)
    def _insert_newline(event) -> None:
        event.current_buffer.insert_text("\n")

    return bindings


def set_mode(mode: str) -> None:
    global _mode, _mode_overridden
    _mode = mode
    _mode_overridden = True


def get_mode() -> str:
    return _mode


def has_mode_override() -> bool:
    return _mode_overridden


def _plain_input(message: str) -> str:
    label = message if message.strip() else "\n› "
    try:
        return builtins.input(label)
    except KeyboardInterrupt:
        console.print(Text("\nInput cancelled.", style="warning"))
        return ""


def prompt_input(message: str, *, input_fn=None, kind: str = "input") -> str:
    if input_fn is not None:
        return input_fn(message)
    if not getattr(sys.stdin, "isatty", lambda: False)() or PromptSession is None:
        return _plain_input(message)
    global _session
    if _session is None:
        path = theme_manager.path.parent / "history"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            history = FileHistory(str(path))
        except OSError, RuntimeError:
            history = None
        try:
            _session = PromptSession(history=history, style=_prompt_style())
        except Exception:
            # Some embedded terminals report TTY input without exposing a usable
            # native console. Fall back to ordinary input in that case.
            return _plain_input(message)
    is_main = message.strip() in _EMPTY_LABELS
    options = {
        "multiline": False,
        "key_bindings": _multiline_key_bindings(),
        "bottom_toolbar": _prompt_toolbar(),
        "placeholder": _prompt_placeholder(message),
        "prompt_continuation": _prompt_continuation,
    }
    if is_main and Completer is not None:
        options["completer"] = _SlashCommandCompleter()
        options["complete_while_typing"] = True
    try:
        return _session.prompt(_prompt_message(message, kind), **options)
    except KeyboardInterrupt:
        console.print(Text("\nInput cancelled.", style="warning"))
        return ""


@dataclass(frozen=True)
class Command:
    name: str
    argument: str = ""


def parse_command(value: str):
    text = value.strip()
    if not text.startswith("/"):
        return None
    parts = text[1:].split(maxsplit=1)
    return Command(
        parts[0].lower() if parts else "", parts[1].strip() if len(parts) > 1 else ""
    )


def command_help() -> str:
    return (
        "/help      show this command list\n"
        "/theme     list themes, or switch with /theme <name>\n"
        "/mode      show mode, or switch build | plan | explore | review\n"
        "/thinking  toggle the model thinking drawer (on | off)\n"
        "/status    show the current session state\n"
        "/clear     clear the terminal\n"
        "/exit      leave HashCode"
    )
