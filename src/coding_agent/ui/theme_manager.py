"""Theme selection and JSON preference persistence."""

import json
import os
from pathlib import Path
from .theme import THEMES


def config_path() -> Path:
    if os.getenv("APPDATA"):
        base = Path(os.environ["APPDATA"])
    else:
        xdg_base = os.getenv("XDG_CONFIG_HOME")
        base = Path(xdg_base) if xdg_base else Path.home() / ".config"
    return base / "hashcode" / "config.json"


class ThemeManager:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else config_path()
        self.name = "monochrome"
        self.load()

    @property
    def theme(self):
        return THEMES[self.name].rich_theme()

    def load(self):
        try:
            value = json.loads(self.path.read_text(encoding="utf-8")).get("theme")
        except OSError, ValueError, AttributeError:
            value = "monochrome"
        self.name = (
            value if isinstance(value, str) and value in THEMES else "monochrome"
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
