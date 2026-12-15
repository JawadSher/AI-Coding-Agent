"""Project exploration tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .path_utils import is_within_base, resolve_project_path


def _resolve_dir(
    path: str | Path, base: str | Path | None, empty_key: str
) -> tuple[Path | None, dict[str, Any] | None]:
    resolved, error = resolve_project_path(path, base)
    if error or resolved is None:
        return None, {"error": error, empty_key: [] if empty_key != "structure" else {}}
    return resolved, None


def list_directory(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
    """List the immediate contents of a directory.

    Returns a dict with 'entries' (list of {name, type, path}) and 'error' if any.
    """
    try:
        dir_path, failure = _resolve_dir(path, base, "entries")
        if failure is not None:
            return failure
        assert dir_path is not None
        if not dir_path.exists():
            return {"error": f"Directory does not exist: {dir_path}", "entries": []}
        if not dir_path.is_dir():
            return {"error": f"Not a directory: {dir_path}", "entries": []}

        entries: list[dict[str, Any]] = []
        for entry in sorted(dir_path.iterdir()):
            if entry.is_symlink():
                entry_type = "symlink"
            elif entry.is_dir():
                entry_type = "directory"
            else:
                entry_type = "file"
            entries.append(
                {
                    "name": entry.name,
                    "type": entry_type,
                    "path": str(entry),
                }
            )
        return {"entries": entries, "error": None}
    except Exception as exc:  # noqa: BLE001 - surface errors to the agent
        return {"error": str(exc), "entries": []}


def find_files(
    path: str | Path, pattern: str, base: str | Path | None = None
) -> dict[str, Any]:
    """Find files matching a glob pattern under a directory.

    Returns a dict with 'files' (list of absolute paths) and 'error' if any.
    """
    try:
        dir_path, failure = _resolve_dir(path, base, "files")
        if failure is not None:
            return failure
        assert dir_path is not None
        if not dir_path.exists():
            return {"error": f"Directory does not exist: {dir_path}", "files": []}
        if not dir_path.is_dir():
            return {"error": f"Not a directory: {dir_path}", "files": []}

        matches: list[str] = []
        for candidate in dir_path.rglob(pattern):
            if not candidate.is_file():
                continue
            try:
                resolved = candidate.resolve()
            except OSError, RuntimeError:
                continue
            if is_within_base(resolved, dir_path):
                matches.append(str(resolved))
        return {"files": sorted(matches), "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "files": []}


def get_project_structure(
    path: str | Path, base: str | Path | None = None, max_depth: int = 3
) -> dict[str, Any]:
    """Build a nested representation of the project structure up to max_depth.

    Returns a dict with 'structure' (nested dict) and 'error' if any.
    """
    try:
        root, failure = _resolve_dir(path, base, "structure")
        if failure is not None:
            return failure
        assert root is not None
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
                    if entry.name.startswith(".") and entry.name not in {
                        ".env",
                        ".python-version",
                        ".gitignore",
                    }:
                        continue
                    if entry.is_symlink():
                        # Never follow symlinks while walking the structure.
                        result[entry.name] = None
                    elif entry.is_dir():
                        result[entry.name + "/"] = build(entry, depth + 1)
                    else:
                        result[entry.name] = None
            except PermissionError:
                result["<permission denied>"] = None
            return result

        return {"structure": build(root, 1), "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "structure": {}}


def get_file_metadata(
    path: str | Path, base: str | Path | None = None
) -> dict[str, Any]:
    """Return metadata (size, modified time, is_dir, etc.) for a file or directory."""
    try:
        file_path, error = resolve_project_path(path, base)
        if error or file_path is None:
            return {"error": error}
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
