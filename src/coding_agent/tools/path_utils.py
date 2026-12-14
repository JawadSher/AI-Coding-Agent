"""Shared path resolution and project-boundary helpers for tools."""

from __future__ import annotations

from pathlib import Path


def resolve_path(path: str | Path, base: str | Path | None = None) -> Path:
    """Resolve ``path``, optionally relative to ``base``, to an absolute path."""
    candidate = Path(path)
    if not candidate.is_absolute() and base is not None:
        candidate = Path(base) / candidate
    return candidate.resolve()


def is_within_base(file_path: Path, base: Path) -> bool:
    """Return True if ``file_path`` is inside ``base`` (prevents traversal)."""
    try:
        file_path.relative_to(base)
        return True
    except ValueError:
        return False


def validate_target(file_path: Path, base: Path | None) -> str | None:
    """Return an error when ``file_path`` is outside the approved base."""
    if base is None:
        return (
            "No base directory specified; cannot operate outside a project directory."
        )
    base_resolved = base if base.is_absolute() else Path.cwd() / base
    base_resolved = base_resolved.resolve()
    file_resolved = file_path.resolve()
    if not is_within_base(file_resolved, base_resolved):
        return (
            f"Access denied: {file_resolved} is outside the approved project directory."
        )
    return None
