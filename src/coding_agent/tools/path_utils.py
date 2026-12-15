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
    try:
        base_resolved = Path(base).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        return f"Cannot resolve the approved project directory: {exc}"
    try:
        file_resolved = Path(file_path).resolve()
    except (OSError, RuntimeError) as exc:
        return f"Cannot resolve target path '{file_path}': {exc}"
    if not is_within_base(file_resolved, base_resolved):
        return (
            f"Access denied: {file_resolved} is outside the approved project directory."
        )
    return None


def resolve_project_path(
    path: str | Path,
    base: str | Path | None = None,
    *,
    follow_symlinks: bool = True,
) -> tuple[Path | None, str | None]:
    """Resolve a path against the approved project root and enforce its boundary.

    Returns ``(resolved_path, error)``. When ``base`` is provided (the normal
    tool/runtime path), relative paths are resolved against it, traversal via
    ``..`` is rejected, and symlink escapes are rejected because resolution
    follows symlinks by default. With ``follow_symlinks=False`` the final
    component is preserved so a deletion targets the link itself instead of
    its target, while parent-directory symlinks are still resolved and checked.
    """
    candidate = Path(path).expanduser()
    if base is None:
        # Legacy direct-call compatibility: tools without an approved project
        # root still resolve paths as before.
        try:
            if follow_symlinks:
                return candidate.resolve(), None
            if candidate.name not in {"", ".", ".."}:
                return candidate.parent.resolve() / candidate.name, None
            return candidate.resolve(), None
        except (OSError, RuntimeError) as exc:
            return None, f"Cannot resolve path '{path}': {exc}"

    try:
        base_resolved = Path(base).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        return None, f"Cannot resolve the approved project directory: {exc}"

    if not candidate.is_absolute():
        candidate = base_resolved / candidate

    try:
        if follow_symlinks:
            resolved = candidate.resolve()
        elif candidate.is_symlink():
            # Preserve the final symlink component; only its parent is resolved.
            resolved = candidate.parent.resolve() / candidate.name
        else:
            resolved = candidate.resolve()
    except (OSError, RuntimeError) as exc:
        return None, f"Cannot resolve target path '{path}': {exc}"

    if not is_within_base(resolved, base_resolved):
        return (
            None,
            f"Access denied: {resolved} is outside the approved project directory.",
        )
    return resolved, None
