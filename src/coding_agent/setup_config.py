"""Guided API configuration for ``hashcode setup``.

Keys are stored in a per-user dotenv file under the HashCode configuration
directory and are never printed back. Existing project `.env` files and
environment variables keep precedence over this user-level fallback.
"""

from __future__ import annotations

import getpass
import os
import re
import tempfile
from pathlib import Path
from typing import Callable

from .paths import user_env_file

_EXPECTED_PREFIXES = {
    "GROQ_API_KEY": "gsk_",
    "TAVILY_API_KEY": "tvly-",
}
_PLACEHOLDER_MARKERS = (
    "your_",
    "your-",
    "_here",
    "-here",
    "placeholder",
    "changeme",
    "example_key",
)
_LINE_RE = re.compile(
    r"^(?P<prefix>\s*(?:export\s+)?)(?P<key>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?P<equals>\s*=\s*)(?P<value>.*?)(?P<newline>\r?\n)?$"
)
_HEADER = "# HashCode user API configuration (keep private)\n"


def validate_api_key(name: str, value: str) -> str | None:
    """Return an error message for an invalid API key, or ``None`` if valid."""
    if not isinstance(value, str):
        return "value must be text"
    key = value.strip()
    if not key:
        return "value is empty"
    if len(key) > 512:
        return "value is too long"
    if any(character.isspace() or ord(character) < 32 for character in key):
        return "value must not contain whitespace or control characters"
    lowered = key.lower()
    if any(marker in lowered for marker in _PLACEHOLDER_MARKERS):
        return "value looks like a placeholder"
    if len(key) < 16:
        return "value is too short"
    prefix = _EXPECTED_PREFIXES.get(name)
    if prefix and not key.startswith(prefix):
        return f"value must start with '{prefix}'"
    return None


def read_config_values(config_file: Path) -> dict[str, str]:
    """Read existing dotenv values without raising on malformed content."""
    try:
        from dotenv import dotenv_values

        values = dotenv_values(config_file)
    except OSError, ValueError:
        return {}
    return {str(key): str(value) for key, value in values.items() if value is not None}


def _format_value(value: str) -> str:
    # Validated API keys only contain safe non-whitespace characters; still
    # quote values that contain characters dotenv could misinterpret.
    if re.fullmatch(r"[A-Za-z0-9._:/@+\-=~]+", value):
        return value
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def updated_env_text(existing: str, updates: dict[str, str]) -> str:
    """Update selected keys while preserving comments, order, and other keys."""
    lines = existing.splitlines(keepends=True)
    seen: set[str] = set()
    output: list[str] = []
    for line in lines:
        match = _LINE_RE.match(line)
        if match and match.group("key") in updates:
            key = match.group("key")
            if key in seen:
                continue
            seen.add(key)
            value = _format_value(updates[key])
            newline = match.group("newline") or "\n"
            output.append(
                f"{match.group('prefix')}{key}{match.group('equals')}"
                f"{value}{newline}"
            )
        else:
            output.append(line)

    if output and not output[-1].endswith(("\n", "\r")):
        output[-1] += "\n"
    if not output:
        output.append(_HEADER)
    for key in ("GROQ_API_KEY", "TAVILY_API_KEY"):
        if key in updates and key not in seen:
            output.append(f"{key}={_format_value(updates[key])}\n")
    for key, value in updates.items():
        if key not in {"GROQ_API_KEY", "TAVILY_API_KEY"} and key not in seen:
            output.append(f"{key}={_format_value(value)}\n")
    return "".join(output)


def _write_private_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".config.env.", dir=str(path.parent)
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temporary_path, 0o600)
        except OSError:
            pass
        os.replace(temporary_path, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except BaseException:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise


def _status_label(name: str, value: str | None) -> str:
    if not value:
        return "not set"
    if validate_api_key(name, value):
        return "configured (invalid format; replacement required)"
    return "configured"


def run_setup(
    config_file: Path | None = None,
    *,
    secret_reader: Callable[[str], str] | None = None,
    output: Callable[[str], None] | None = None,
) -> int:
    """Guide the user through setting the Groq and Tavily API keys."""
    target = Path(config_file) if config_file is not None else user_env_file()
    reader = secret_reader or getpass.getpass
    write = output or print
    existing = read_config_values(target)

    write("HashCode API setup")
    write(f"Configuration file: {target}")
    for name in ("GROQ_API_KEY", "TAVILY_API_KEY"):
        write(f"  {name}: {_status_label(name, existing.get(name))}")
    write("Keys are hidden while typing and are never printed back.")
    write("Press Ctrl+C to cancel without changing the current file.")

    updated: dict[str, str] = {}
    for name, label in (
        ("GROQ_API_KEY", "Groq API key"),
        ("TAVILY_API_KEY", "Tavily API key"),
    ):
        current = existing.get(name, "").strip()
        current_valid = current and validate_api_key(name, current) is None
        while True:
            suffix = "leave blank to keep current key" if current_valid else "required"
            try:
                answer = reader(f"{label} ({name}, {suffix}): ")
            except EOFError, KeyboardInterrupt:
                write("Setup cancelled; existing configuration was not changed.")
                return 1
            candidate = (answer or "").strip()
            if not candidate:
                if current_valid:
                    updated[name] = current
                    break
                write(f"{name} is required or the existing value is invalid.")
                continue
            error = validate_api_key(name, candidate)
            if error:
                write(f"Invalid {name}: {error}.")
                continue
            updated[name] = candidate
            break

    try:
        existing_text = target.read_text(encoding="utf-8") if target.is_file() else ""
        new_text = updated_env_text(existing_text, updated)
        _write_private_file(target, new_text)
    except OSError as exc:
        write(f"Could not write configuration file: {exc}")
        return 1

    verified = read_config_values(target)
    for name in ("GROQ_API_KEY", "TAVILY_API_KEY"):
        if verified.get(name) != updated[name]:
            write(f"Configuration verification failed for {name}.")
            return 1

    write("API configuration saved.")
    for name in ("GROQ_API_KEY", "TAVILY_API_KEY"):
        write(f"  {name}: configured")
    write("Run 'hashcode' in a project directory to start.")
    return 0
