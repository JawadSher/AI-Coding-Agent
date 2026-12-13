"""File modification tools with safety guards."""

from __future__ import annotations

import difflib
import shutil
from pathlib import Path
from typing import Any

from .formatting import format_document, validate_syntax


def _resolve_path(path: str | Path, base: str | Path | None = None) -> Path:
    p = Path(path)
    if not p.is_absolute() and base is not None:
        p = Path(base) / p
    return p.resolve()


def _is_within_base(file_path: Path, base: Path) -> bool:
    """Return True if file_path is inside base (prevents path traversal)."""
    try:
        file_path.relative_to(base)
        return True
    except ValueError:
        return False


def _validate_target(file_path: Path, base: Path | None) -> str | None:
    """Validate that the target file is within the allowed base directory."""
    if base is None:
        return (
            "No base directory specified; cannot operate outside a project directory."
        )
    base_resolved = base if base.is_absolute() else Path.cwd() / base
    base_resolved = base_resolved.resolve()
    file_resolved = file_path.resolve()
    if not _is_within_base(file_resolved, base_resolved):
        return (
            f"Access denied: {file_resolved} is outside the approved project directory."
        )
    return None


def _backup_file(file_path: Path) -> str | None:
    """Preserve the original file before a successful targeted update."""
    backup_path = file_path.with_name(f"{file_path.name}.coding-agent.bak")
    try:
        shutil.copy2(file_path, backup_path)
        return str(backup_path)
    except OSError:
        return None


def _write_validated(file_path: Path, proposed: str, diff: str) -> dict[str, Any]:
    """Validate, back up, write, and format proposed content."""
    syntax = validate_syntax(file_path, proposed)
    if syntax["valid"] is False:
        return {"success": False, "diff": diff, "error": syntax["error"]}

    backup = _backup_file(file_path)
    file_path.write_text(proposed, encoding="utf-8")
    formatting = format_document(file_path)
    if not formatting["success"]:
        return {
            "success": True,
            "diff": diff,
            "error": None,
            "format_warning": formatting["error"],
            "backup": backup,
        }
    return {"success": True, "diff": diff, "error": None, "backup": backup}


def replace_text(
    path: str | Path,
    old_text: str,
    new_text: str,
    base: str | Path | None = None,
    require_exact_match: bool = True,
) -> dict[str, Any]:
    """Replace old_text with new_text in a file.

    If require_exact_match is True, old_text must appear exactly once.
    Returns a dict with 'success', 'diff', and 'error'.
    """
    try:
        file_path = _resolve_path(path, base)
        base_path = Path(base).resolve() if base else None
        if base_path:
            err = _validate_target(file_path, base_path)
            if err:
                return {"success": False, "diff": "", "error": err}

        if not file_path.exists():
            return {
                "success": False,
                "diff": "",
                "error": f"File does not exist: {file_path}",
            }
        if not file_path.is_file():
            return {"success": False, "diff": "", "error": f"Not a file: {file_path}"}

        original = file_path.read_text(encoding="utf-8")
        count = original.count(old_text)
        if count == 0:
            return {
                "success": False,
                "diff": "",
                "error": f"old_text not found in file (0 occurrences).",
            }
        if require_exact_match and count > 1:
            return {
                "success": False,
                "diff": "",
                "error": f"old_text appears {count} times; require_exact_match=True but match is not unique.",
            }

        proposed = original.replace(old_text, new_text)
        diff = _make_diff(original, proposed, str(file_path))
        return _write_validated(file_path, proposed, diff)
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "diff": "", "error": str(exc)}


def replace_lines(
    path: str | Path,
    start_line: int,
    end_line: int,
    new_content: str,
    base: str | Path | None = None,
) -> dict[str, Any]:
    """Replace lines start_line through end_line (1-based, inclusive) with new_content."""
    try:
        file_path = _resolve_path(path, base)
        base_path = Path(base).resolve() if base else None
        if base_path:
            err = _validate_target(file_path, base_path)
            if err:
                return {"success": False, "diff": "", "error": err}

        if not file_path.exists():
            return {
                "success": False,
                "diff": "",
                "error": f"File does not exist: {file_path}",
            }
        if not file_path.is_file():
            return {"success": False, "diff": "", "error": f"Not a file: {file_path}"}

        lines = file_path.read_text(encoding="utf-8").splitlines(keepends=True)
        start = max(1, start_line)
        end = min(len(lines), end_line)
        if start > end:
            return {
                "success": False,
                "diff": "",
                "error": f"Invalid line range: {start_line}-{end_line}",
            }

        original = "".join(lines)
        replacement_lines = new_content.splitlines(keepends=True)
        if replacement_lines and not replacement_lines[-1].endswith("\n"):
            replacement_lines[-1] += "\n"
        new_lines = lines[: start - 1] + replacement_lines + lines[end:]
        proposed = "".join(new_lines)

        diff = _make_diff(original, proposed, str(file_path))
        return _write_validated(file_path, proposed, diff)
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "diff": "", "error": str(exc)}


def insert_lines(
    path: str | Path,
    line_number: int,
    content: str,
    base: str | Path | None = None,
) -> dict[str, Any]:
    """Insert content at line_number (1-based). Inserts before the given line."""
    try:
        file_path = _resolve_path(path, base)
        base_path = Path(base).resolve() if base else None
        if base_path:
            err = _validate_target(file_path, base_path)
            if err:
                return {"success": False, "diff": "", "error": err}

        if not file_path.exists():
            return {
                "success": False,
                "diff": "",
                "error": f"File does not exist: {file_path}",
            }
        if not file_path.is_file():
            return {"success": False, "diff": "", "error": f"Not a file: {file_path}"}

        lines = file_path.read_text(encoding="utf-8").splitlines(keepends=True)
        insert_at = max(1, min(line_number, len(lines) + 1))
        insertion = content.splitlines(keepends=True)
        if insertion and not insertion[-1].endswith("\n"):
            insertion[-1] += "\n"
        new_lines = lines[: insert_at - 1] + insertion + lines[insert_at - 1 :]

        original = "".join(lines)
        proposed = "".join(new_lines)
        diff = _make_diff(original, proposed, str(file_path))
        return _write_validated(file_path, proposed, diff)
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "diff": "", "error": str(exc)}


def create_file(
    path: str | Path, content: str, base: str | Path | None = None
) -> dict[str, Any]:
    """Create a new file, or verify that an existing file already has the exact content."""
    try:
        file_path = _resolve_path(path, base)
        base_path = Path(base).resolve() if base else None
        if base_path:
            err = _validate_target(file_path, base_path)
            if err:
                return {"success": False, "error": err}

        if file_path.exists():
            if not file_path.is_file():
                return {"success": False, "error": f"Not a file: {file_path}"}
            existing = file_path.read_text(encoding="utf-8")
            if existing == content:
                return {
                    "success": True,
                    "error": None,
                    "already_present": True,
                }
            return {
                "success": False,
                "error": f"File already exists with different content: {file_path}",
            }

        # Create parent directories if needed
        file_path.parent.mkdir(parents=True, exist_ok=True)
        syntax = validate_syntax(file_path, content)
        if syntax["valid"] is False:
            return {"success": False, "error": syntax["error"]}
        file_path.write_text(content, encoding="utf-8")
        formatting = format_document(file_path)
        if not formatting["success"]:
            return {
                "success": True,
                "error": None,
                "format_warning": formatting["error"],
            }
        return {"success": True, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}


def delete_file(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
    """Delete a file. Returns success/failure."""
    try:
        file_path = _resolve_path(path, base)
        base_path = Path(base).resolve() if base else None
        if base_path:
            err = _validate_target(file_path, base_path)
            if err:
                return {"success": False, "error": err}

        if not file_path.exists():
            return {"success": False, "error": f"File does not exist: {file_path}"}
        if not file_path.is_file():
            return {"success": False, "error": f"Not a file: {file_path}"}

        file_path.unlink()
        return {"success": True, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}


def get_file_diff(
    path: str | Path, proposed_content: str, base: str | Path | None = None
) -> dict[str, Any]:
    """Generate a diff between the current file content and proposed content without writing."""
    try:
        file_path = _resolve_path(path, base)
        if not file_path.exists():
            return {"error": f"File does not exist: {file_path}", "diff": ""}
        if not file_path.is_file():
            return {"error": f"Not a file: {file_path}", "diff": ""}

        original = file_path.read_text(encoding="utf-8")
        diff = _make_diff(original, proposed_content, str(file_path))
        return {"diff": diff, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "diff": ""}


def _make_diff(original: str, proposed: str, filename: str) -> str:
    """Produce a unified diff string between original and proposed content."""
    orig_lines = original.splitlines(keepends=True)
    prop_lines = proposed.splitlines(keepends=True)
    diff = difflib.unified_diff(
        orig_lines,
        prop_lines,
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
        lineterm="",
    )
    return "".join(diff)
