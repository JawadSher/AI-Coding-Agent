"""Project exploration tools."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _resolve_path(path: str | Path, base: str | Path | None = None) -> Path:
    """Resolve a path, optionally relative to a base directory, and return it."""
    p = Path(path)
    if not p.is_absolute() and base is not None:
        p = Path(base) / p
    return p.resolve()


def list_directory(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
    """List the immediate contents of a directory.

    Returns a dict with 'entries' (list of {name, type, path}) and 'error' if any.
    """
    try:
        dir_path = _resolve_path(path, base)
        if not dir_path.exists():
            return {"error": f"Directory does not exist: {dir_path}", "entries": []}
        if not dir_path.is_dir():
            return {"error": f"Not a directory: {dir_path}", "entries": []}

        entries: list[dict[str, Any]] = []
        for entry in sorted(dir_path.iterdir()):
            entries.append(
                {
                    "name": entry.name,
                    "type": "directory" if entry.is_dir() else "file",
                    "path": str(entry),
                }
            )
        return {"entries": entries, "error": None}
    except Exception as exc:  # noqa: BLE001 - surface errors to the agent
        return {"error": str(exc), "entries": []}


def find_files(path: str | Path, pattern: str, base: str | Path | None = None) -> dict[str, Any]:
    """Find files matching a glob pattern under a directory.

    Returns a dict with 'files' (list of absolute paths) and 'error' if any.
    """
    try:
        dir_path = _resolve_path(path, base)
        if not dir_path.exists():
            return {"error": f"Directory does not exist: {dir_path}", "files": []}
        if not dir_path.is_dir():
            return {"error": f"Not a directory: {dir_path}", "files": []}

        matches = [str(p) for p in dir_path.rglob(pattern) if p.is_file()]
        return {"files": sorted(matches), "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "files": []}


def get_project_structure(path: str | Path, base: str | Path | None = None, max_depth: int = 3) -> dict[str, Any]:
    """Build a nested representation of the project structure up to max_depth.

    Returns a dict with 'structure' (nested dict) and 'error' if any.
    """
    try:
        root = _resolve_path(path, base)
        if not root.exists():
            return {"error": f"Directory does not exist: {root}", "structure": {}}
        if not root.is_dir():
            return {"error": f"Not a directory: {root}", "structure": {}}

        def build(dir_path: Path, depth: int) -> dict[str, Any]:
            if depth > max_depth:
                return {}
            result: dict[str, Any] = {}
            try:
                for entry in sorted(dir_path.iterdir()):
                    if entry.name.startswith(".") and entry.name not in {".env", ".python-version", ".gitignore"}:
                        continue
                    if entry.is_dir():
                        result[entry.name + "/"] = build(entry, depth + 1)
                    else:
                        result[entry.name] = None
            except PermissionError:
                result["<permission denied>"] = None
            return result

        return {"structure": build(root, 1), "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "structure": {}}


def get_file_metadata(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
    """Return metadata (size, modified time, is_dir, etc.) for a file or directory."""
    try:
        file_path = _resolve_path(path, base)
        if not file_path.exists():
            return {"error": f"Path does not exist: {file_path}"}

        stat = file_path.stat()
        return {
            "path": str(file_path),
            "name": file_path.name,
            "is_directory": file_path.is_dir(),
            "is_file": file_path.is_file(),
            "size_bytes": stat.st_size,
            "modified_at": stat.st_mtime,
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}
