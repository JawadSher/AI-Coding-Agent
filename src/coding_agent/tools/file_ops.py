"""File reading and searching tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _resolve_path(path: str | Path, base: str | Path | None = None) -> Path:
    p = Path(path)
    if not p.is_absolute() and base is not None:
        p = Path(base) / p
    return p.resolve()


def read_file(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
    """Read the complete contents of a file.

    Returns a dict with 'content' (str) and 'error' if any.
    """
    try:
        file_path = _resolve_path(path, base)
        if not file_path.exists():
            return {"error": f"File does not exist: {file_path}", "content": ""}
        if not file_path.is_file():
            return {"error": f"Not a file: {file_path}", "content": ""}

        content = file_path.read_text(encoding="utf-8")
        return {"content": content, "error": None}
    except UnicodeDecodeError:
        return {"error": f"File is not valid UTF-8 text: {file_path}", "content": ""}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "content": ""}


def read_file_lines(
    path: str | Path, start_line: int, end_line: int, base: str | Path | None = None
) -> dict[str, Any]:
    """Read a specific range of lines (1-based, inclusive) from a file."""
    try:
        file_path = _resolve_path(path, base)
        if not file_path.exists():
            return {"error": f"File does not exist: {file_path}", "lines": []}
        if not file_path.is_file():
            return {"error": f"Not a file: {file_path}", "lines": []}

        all_lines = file_path.read_text(encoding="utf-8").splitlines()
        # Clamp to valid range
        start = max(1, start_line)
        end = min(len(all_lines), end_line)
        if start > end:
            return {"error": f"Invalid line range: {start_line}-{end_line}", "lines": []}

        selected = all_lines[start - 1 : end]
        numbered = [f"{i + start}:{line}" for i, line in enumerate(selected)]
        return {"lines": numbered, "error": None}
    except UnicodeDecodeError:
        return {"error": f"File is not valid UTF-8 text: {file_path}", "lines": []}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "lines": []}


def search_in_file(path: str | Path, query: str, base: str | Path | None = None) -> dict[str, Any]:
    """Search for a word or phrase in a file, returning matching lines with line numbers."""
    try:
        file_path = _resolve_path(path, base)
        if not file_path.exists():
            return {"error": f"File does not exist: {file_path}", "matches": []}
        if not file_path.is_file():
            return {"error": f"Not a file: {file_path}", "matches": []}

        matches: list[dict[str, Any]] = []
        for line_number, line in enumerate(
            file_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if query in line:
                matches.append({"line_number": line_number, "line": line})

        return {"matches": matches, "error": None}
    except UnicodeDecodeError:
        return {"error": f"File is not valid UTF-8 text: {file_path}", "matches": []}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "matches": []}


def search_project(path: str | Path, query: str, base: str | Path | None = None) -> dict[str, Any]:
    """Search for a word or phrase across all text files in a directory tree."""
    try:
        root = _resolve_path(path, base)
        if not root.exists():
            return {"error": f"Directory does not exist: {root}", "results": []}
        if not root.is_dir():
            return {"error": f"Not a directory: {root}", "results": []}

        results: list[dict[str, Any]] = []
        for file_path in sorted(root.rglob("*")):
            if not file_path.is_file():
                continue
            # Skip binary-ish / large files and common non-source dirs
            if any(part.startswith(".") for part in file_path.parts):
                continue
            try:
                text = file_path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for line_number, line in enumerate(text.splitlines(), start=1):
                if query in line:
                    results.append(
                        {
                            "file": str(file_path),
                            "line_number": line_number,
                            "line": line,
                        }
                    )

        return {"results": results, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "results": []}


def find_function_or_class(path: str | Path, name: str, base: str | Path | None = None) -> dict[str, Any]:
    """Find occurrences of a function or class definition by name in a file.

    Looks for Python-style `def name(` or `class name` definitions.
    """
    try:
        file_path = _resolve_path(path, base)
        if not file_path.exists():
            return {"error": f"File does not exist: {file_path}", "matches": []}
        if not file_path.is_file():
            return {"error": f"Not a file: {file_path}", "matches": []}

        matches: list[dict[str, Any]] = []
        for line_number, line in enumerate(
            file_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            stripped = line.strip()
            if stripped.startswith(f"def {name}(") or stripped.startswith(f"class {name}"):
                matches.append({"line_number": line_number, "line": line})

        return {"matches": matches, "error": None}
    except UnicodeDecodeError:
        return {"error": f"File is not valid UTF-8 text: {file_path}", "matches": []}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "matches": []}
