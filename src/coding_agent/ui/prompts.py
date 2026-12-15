"""Interactive input and slash-command parsing."""

import builtins
import sys
from dataclasses import dataclass
from .console import console
from ..config import GROQ_MODEL, PERMISSION_MODE
from rich.text import Text
from .theme_manager import theme_manager

try:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.styles import Style
except ImportError:  # pragma: no cover
    PromptSession = FileHistory = KeyBindings = Keys = Style = None

_session = None
_mode = "build"
_mode_overridden = False


def _prompt_toolbar():
    return [
        ("class:toolbar.mode", f" {_mode.upper()} "),
        ("class:toolbar", f" | {PERMISSION_MODE.upper()} | {GROQ_MODEL}  "),
        ("class:toolbar.hint", "Ctrl+Enter newline  |  Enter send  |  /help"),
    ]


def _prompt_style():
    return Style.from_dict(
        {
            "prompt": "bold #eeeeee",
            "bottom-toolbar": "bg:#202020 #888888",
            "toolbar.mode": "bg:#303030 #ffffff bold",
            "toolbar.hint": "bg:#202020 #777777",
        }
    )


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
    try:
        return builtins.input(message)
    except KeyboardInterrupt:
        console.print(Text("\nInput cancelled.", style="warning"))
        return ""


def prompt_input(message: str, *, input_fn=None) -> str:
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
    try:
        prompt_label = message.strip() or "›"
        return _session.prompt(
            [("class:prompt", f"{prompt_label} ")],
            multiline=False,
            key_bindings=_multiline_key_bindings(),
            bottom_toolbar=_prompt_toolbar(),
        )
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
    return "/help  /theme [name]  /mode [build|plan|explore|review]  /status  /clear  /exit"
