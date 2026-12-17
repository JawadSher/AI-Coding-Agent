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
    from prompt_toolkit.filters import Condition
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.layout import Dimension
    from prompt_toolkit.styles import Style
except ImportError:  # pragma: no cover
    PromptSession = FileHistory = KeyBindings = Keys = Dimension = Style = Condition = None
    Completer = Completion = None

_session = None
_mode = "build"
_mode_overridden = False
_palette_draft: tuple[str, int] | None = None
_EMPTY_LABELS = {"", "›"}

COMMANDS = (
    "/help",
    "/theme",
    "/mode",
    "/thinking",
    "/activity",
    "/status",
    "/tools",
    "/clear",
    "/exit",
)
_COMMAND_CATEGORIES = {
    "/help": "General",
    "/theme": "Appearance",
    "/mode": "Agent",
    "/thinking": "Activity",
    "/activity": "Activity",
    "/status": "Session",
    "/tools": "Activity",
    "/clear": "Session",
    "/exit": "Session",
}


class _SlashCommandCompleter(Completer):  # type: ignore[misc]
    """Complete slash commands while the composer starts with ``/``."""

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/") or " " in text:
            return
        for command in COMMANDS:
            if command.startswith(text):
                yield Completion(
                    command,
                    start_position=-len(text),
                    display_meta=_COMMAND_CATEGORIES.get(command, "Command"),
                )


def _prompt_toolbar():
    """Build the composer metadata row and its right-aligned footer."""
    width = _composer_width()
    rail = [("class:composer-rail", "┃")]

    provider = " Groq"
    permission = PERMISSION_MODE.lower()
    effort = ""
    try:
        from ..config import GROQ_MODEL as _model
        model = _model
    except Exception:  # pragma: no cover - config always available
        model = ""
    fixed_width = len(_mode.capitalize()) + len(provider) + len(permission) + 12
    model_limit = max(8, width - fixed_width)
    if len(model) > model_limit:
        model = model[: max(1, model_limit - 1)] + "…"

    metadata = rail + [
        ("class:composer-fill", " "),
        ("class:composer-mode", _mode.capitalize()),
        ("class:composer-separator", "  ·  "),
        ("class:composer-model", model),
        ("class:composer-provider", provider),
        ("class:composer-separator", "  ·  "),
        ("class:composer-permission", permission),
    ]
    if effort:
        metadata.append(("class:composer-separator", "  ·  "))
        metadata.append(("class:composer-permission", effort))

    metadata_width = sum(len(fragment) for _style, fragment in metadata)
    metadata.extend(
        [("class:composer-fill", " " * max(0, width - metadata_width)), ("", "\n")]
    )

    hints = [
        ("class:composer-key", "shift+tab"),
        ("class:composer-hint", " agents   "),
        ("class:composer-key", "ctrl+p"),
        ("class:composer-hint", " commands"),
    ]
    hints_width = sum(len(fragment) for _style, fragment in hints)
    footer_gap = max(1, width - 1 - hints_width)
    footer = [
        ("class:composer-hint", "~"),
        ("class:composer-hint", " " * footer_gap),
        *hints,
    ]
    return metadata + footer


def _composer_width() -> int:
    """Return the terminal width available inside the composer margins."""
    width = console.width
    if _session is not None:
        try:
            width = _session.app.output.get_size().columns
        except (AttributeError, OSError, RuntimeError):
            pass
    return max(20, width - 2)


def _prompt_style():
    return Style.from_dict(
        {
            # Reset prompt_toolkit's default ``bottom-toolbar: reverse`` style,
            # which otherwise turns the composer panel into a light bar.
            "bottom-toolbar": "noreverse bg:#1a1a1a #c9d1d9",
            "bottom-toolbar.text": "noreverse bg:#1a1a1a #c9d1d9",
            "prompt": "bg:#1a1a1a #eeeeee",
            "prompt.mode": "bg:#1a1a1a bold #eeeeee",
            "prompt.meta": "bg:#1a1a1a #8b949e",
            "prompt.border": "#30363d",
            "prompt.permission": "bg:#1a1a1a #d29922",
            "prompt.danger": "bg:#1a1a1a #f85149",
            "prompt.input": "bg:#1a1a1a bold #eeeeee",
            "composer-panel": "noreverse bg:#1a1a1a #c9d1d9",
            "placeholder": "bg:#1a1a1a #6e7681",
            "composer-fill": "bg:#1a1a1a #c9d1d9",
            "composer-rail": "bg:#1a1a1a #58a6ff bold",
            "composer-mode": "bg:#1a1a1a #58a6ff bold",
            "composer-model": "bg:#1a1a1a #c9d1d9",
            "composer-provider": "bg:#1a1a1a #8b949e",
            "composer-separator": "bg:#1a1a1a #8b949e",
            "composer-permission": "bg:#1a1a1a #d29922 bold",
            "composer-footer": "bg:default #8b949e",
            "composer-hint": "bg:default #8b949e",
            "composer-key": "bg:default #eeeeee bold",
            "completion-menu.completion": "bg:#1a1a1a #c9d1d9",
            "completion-menu.completion.current": "bg:#30363d #ffffff",
            "completion-menu.meta.completion": "bg:#1a1a1a #8b949e",
            "completion-menu.meta.completion.current": "bg:#30363d #a0a0a0",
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
        return [("class:composer-rail", "┃"), ("class:prompt", f" {label} ")]
    return [
        ("class:composer-rail", "┃"),
        ("class:prompt.input", " "),
    ]


def _prompt_continuation(width, line_number, is_soft_wrap):
    return [
        ("class:composer-rail", "┃"),
        ("class:prompt.input", " " * max(1, width - 1)),
    ]


def _prompt_placeholder(message: str):
    if message.strip() in _EMPTY_LABELS:
        return "Ask anything…  (/help for commands)"
    return None


def _multiline_key_bindings(*, palette_enabled: bool = True):
    """Bind multiline input and the optional Ctrl+P command picker."""
    if KeyBindings is None:
        return None
    bindings = KeyBindings()

    @bindings.add(Keys.ControlJ)
    def _insert_newline(event) -> None:
        event.current_buffer.insert_text("\n")

    if palette_enabled:
        @bindings.add(Keys.BackTab)
        def _cycle_agent_mode(event) -> None:
            global _mode, _mode_overridden
            modes = ("build", "plan", "explore", "review")
            _mode = modes[(modes.index(_mode) + 1) % len(modes)]
            _mode_overridden = True
            event.app.invalidate()

    if palette_enabled:
        @bindings.add(Keys.ControlP)
        def _open_command_palette(event) -> None:
            global _palette_draft
            buffer = event.current_buffer
            if _palette_draft is None:
                _palette_draft = (buffer.text, buffer.cursor_position)
            buffer.text = "/"
            buffer.cursor_position = 1
            buffer.start_completion(select_first=True)

        @bindings.add(
            Keys.Escape, filter=Condition(lambda: _palette_draft is not None)
        )
        def _close_command_palette(event) -> None:
            global _palette_draft
            text, cursor_position = _palette_draft
            buffer = event.current_buffer
            buffer.text = text
            buffer.cursor_position = min(cursor_position, len(text))
            _palette_draft = None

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


def _apply_session_layout() -> None:
    """Size and style the input row and toolbar as the composer panel."""
    composer_width = Dimension.exact(_composer_width())
    for window in _session.layout.find_all_windows():
        control = window.content
        if getattr(control, "buffer", None) is _session.default_buffer:
            window.style = "class:composer-panel"
            window.width = composer_width
        elif window.style == "class:bottom-toolbar":
            window.style = "class:composer-panel"
            window.width = composer_width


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
    try:
        _apply_session_layout()
    except Exception:
        pass
    is_main = message.strip() in _EMPTY_LABELS
    options = {
        "multiline": False,
        "key_bindings": _multiline_key_bindings(palette_enabled=is_main),
        "bottom_toolbar": _prompt_toolbar if is_main else None,
        "placeholder": _prompt_placeholder(message),
        "prompt_continuation": _prompt_continuation,
    }
    if is_main and Completer is not None:
        options["completer"] = _SlashCommandCompleter()
        options["complete_while_typing"] = True
    try:
        # The submitted request is rendered once in the framed transcript;
        # approvals keep their question visible after the answer is entered.
        _session.erase_when_done = is_main
        result = _session.prompt(_prompt_message(message, kind), **options)
        return result
    except KeyboardInterrupt:
        console.print(Text("\nInput cancelled.", style="warning"))
        return ""
    finally:
        global _palette_draft
        _palette_draft = None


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
        "Ctrl+P  search commands; Esc restores the current draft\n"
        "/help      show this command list\n"
        "/theme     list themes, or switch with /theme <name>\n"
        "/mode      show mode, or switch build | plan | explore | review\n"
        "/thinking  alias for safe /activity details\n"
        "/activity  show or hide observable tool activity\n"
        "/tools     alias for /activity\n"
        "/status    show the current session state\n"
        "/clear     clear the terminal\n"
        "/exit      leave HashCode"
    )
