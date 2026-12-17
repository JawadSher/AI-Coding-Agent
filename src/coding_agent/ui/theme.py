"""Semantic terminal themes used by the HashCode presentation layer."""

from dataclasses import dataclass
from rich.theme import Theme


@dataclass(frozen=True)
class ThemeDefinition:
    name: str
    description: str
    styles: dict[str, str]

    def rich_theme(self) -> Theme:
        return Theme(self.styles, inherit=False)


_TOKENS = {
    "primary": "bold white",
    "secondary": "white",
    "muted": "dim white",
    "success": "bold white",
    "warning": "bold white",
    "error": "bold white",
    "info": "dim white",
    "border": "white",
    "panel": "on #202020",
    "panel.border": "white",
    "user_input": "bold white",
    "assistant": "white",
    "tool": "white",
    "permission": "bold white",
    "diff.add": "white",
    "diff.remove": "white",
    "accent": "bold white",
    "accent.secondary": "white",
    "metadata": "dim white",
}
THEMES = {
    "opencode": ThemeDefinition(
        "opencode",
        "Near-black background, dark gray panels, light text, muted metadata, "
        "with a consistent accent color for focus and active states.",
        {
            **_TOKENS,
            "primary": "bold #eeeeee",
            "secondary": "#c9d1d9",
            "muted": "#8b949e",
            "success": "bold #3fb950",
            "warning": "#d29922",
            "error": "#f85149",
            "info": "#58a6ff",
            "border": "#30363d",
            "panel": "on #0d1117",
            "panel.border": "#30363d",
            "accent": "bold #58a6ff",
            "accent.secondary": "#d29922",
            "metadata": "#8b949e",
            "user_input": "bold #eeeeee",
            "assistant": "#c9d1d9",
            "tool": "#79c0ff",
            "permission": "bold #d29922",
            "diff.add": "#3fb950",
            "diff.remove": "#f85149",
        },
    ),
    "monochrome": ThemeDefinition("monochrome", "Restrained grayscale.", _TOKENS),
    "tokyo-night": ThemeDefinition(
        "tokyo-night",
        "Cool blue and violet accents.",
        {
            **_TOKENS,
            "primary": "bold #c0caf5",
            "secondary": "#a9b1d6",
            "muted": "#565f89",
            "success": "bold #9ece6a",
            "warning": "bold #e0af68",
            "error": "bold #f7768e",
            "info": "#7aa2f7",
            "border": "#3b4261",
            "user_input": "bold #bb9af7",
            "assistant": "#c0caf5",
            "tool": "#7dcfff",
            "permission": "bold #e0af68",
            "diff.add": "#9ece6a",
            "diff.remove": "#f7768e",
        },
    ),
    "catppuccin-mocha": ThemeDefinition(
        "catppuccin-mocha",
        "Soft pastel accents on a dark palette.",
        {
            **_TOKENS,
            "primary": "bold #cdd6f4",
            "secondary": "#bac2de",
            "muted": "#6c7086",
            "success": "bold #a6e3a1",
            "warning": "bold #f9e2af",
            "error": "bold #f38ba8",
            "info": "#89b4fa",
            "border": "#585b70",
            "user_input": "bold #cba6f7",
            "assistant": "#cdd6f4",
            "tool": "#89dceb",
            "permission": "bold #f9e2af",
            "diff.add": "#a6e3a1",
            "diff.remove": "#f38ba8",
        },
    ),
    "dracula": ThemeDefinition(
        "dracula",
        "High contrast purple and pink accents.",
        {
            **_TOKENS,
            "primary": "bold #f8f8f2",
            "secondary": "#e2e2dc",
            "muted": "#6272a4",
            "success": "bold #50fa7b",
            "warning": "bold #f1fa8c",
            "error": "bold #ff5555",
            "info": "#8be9fd",
            "border": "#6272a4",
            "user_input": "bold #ff79c6",
            "assistant": "#f8f8f2",
            "tool": "#8be9fd",
            "permission": "bold #ffb86c",
            "diff.add": "#50fa7b",
            "diff.remove": "#ff5555",
        },
    ),
    "nord": ThemeDefinition(
        "nord",
        "Muted arctic blue and teal accents.",
        {
            **_TOKENS,
            "primary": "bold #eceff4",
            "secondary": "#d8dee9",
            "muted": "#616e88",
            "success": "bold #a3be8c",
            "warning": "bold #ebcb8b",
            "error": "bold #bf616a",
            "info": "#81a1c1",
            "border": "#4c566a",
            "user_input": "bold #88c0d0",
            "assistant": "#eceff4",
            "tool": "#8fbcbb",
            "permission": "bold #ebcb8b",
            "diff.add": "#a3be8c",
            "diff.remove": "#bf616a",
        },
    ),
}

DEFAULT_THEME = "opencode"
