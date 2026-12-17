"""Terminal presentation layer for HashCode."""

from .components import (
    render_command_palette,
    render_composer_panel,
    render_error,
    render_header,
    render_task_summary,
    render_tool_activity,
    render_user_message,
    render_verification,
    status,
)
from .console import console, refresh_console
from .theme import THEMES
from .theme_manager import ThemeManager, theme_manager

__all__ = [
    "THEMES",
    "ThemeManager",
    "console",
    "refresh_console",
    "render_command_palette",
    "render_composer_panel",
    "render_error",
    "render_header",
    "render_task_summary",
    "render_tool_activity",
    "render_user_message",
    "render_verification",
    "status",
    "theme_manager",
]
