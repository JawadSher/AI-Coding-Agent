"""Central Rich console with terminal and color capability handling."""

import os
import sys
from rich.console import Console
from .theme_manager import theme_manager


def make_console(*, file=None, force_terminal=None):
    target = file or sys.stdout
    interactive = bool(getattr(target, "isatty", lambda: False)())
    forced = interactive if force_terminal is None else force_terminal
    color_system = None if os.getenv("NO_COLOR") is not None or not forced else "auto"
    return Console(
        file=file,
        theme=theme_manager.theme,
        color_system=color_system,
        force_terminal=forced,
        markup=False,
        highlight=False,
    )


console = make_console()


def refresh_console():
    global console
    console = make_console()
