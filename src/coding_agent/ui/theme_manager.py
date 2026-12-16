"""Theme selection and JSON preference persistence."""

import json
from pathlib import Path

from ..paths import user_json_config_file
from .theme import DEFAULT_THEME, THEMES


def config_path() -> Path:
    return user_json_config_file()


class ThemeManager:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else config_path()
        self.name = DEFAULT_THEME
        self.load()

    @property
    def theme(self):
        return THEMES[self.name].rich_theme()

    def load(self):
        try:
            value = json.loads(self.path.read_text(encoding="utf-8")).get("theme")
        except OSError, ValueError, AttributeError:
            value = DEFAULT_THEME
        self.name = (
            value if isinstance(value, str) and value in THEMES else DEFAULT_THEME
        )
        return self.name

    def select(self, name: str, *, persist=True) -> bool:
        normalized = name.strip().lower()
        if normalized not in THEMES:
            return False
        self.name = normalized
        if persist:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    current = json.loads(self.path.read_text(encoding="utf-8"))
                except OSError, ValueError:
                    current = {}
                if not isinstance(current, dict):
                    current = {}
                if current.get("theme") != normalized:
                    current["theme"] = normalized
                    self.path.write_text(
                        json.dumps(current, indent=2) + "\n", encoding="utf-8"
                    )
            except OSError:
                # Keep the chosen theme for this run even when preferences
                # cannot be written (for example, a read-only config folder).
                return True
        return True


theme_manager = ThemeManager()
