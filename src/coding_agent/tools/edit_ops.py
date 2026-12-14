"""File modification tools with safety guards."""

from __future__ import annotations

import difflib
import os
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


def _backup_path(file_path: Path) -> str | None:
    """Preserve a file or directory tree before deletion.

    The backup sits next to the target as ``<name>.coding-agent.bak`` so it
    can be restored by renaming it back. Returns the backup path or None.
    """
    backup_path = file_path.with_name(f"{file_path.name}.coding-agent.bak")
    try:
        if backup_path.exists():
            if backup_path.is_dir() and not backup_path.is_symlink():
                shutil.rmtree(backup_path)
            else:
                backup_path.unlink()
        if file_path.is_dir() and not file_path.is_symlink():
            shutil.copytree(file_path, backup_path, symlinks=True)
        else:
            shutil.copy2(file_path, backup_path, follow_symlinks=False)
        return str(backup_path)
    except OSError:
        return None


def _remove_path(file_path: Path) -> None:
    """Remove a file, symlink, or directory tree without following symlinks."""
    if file_path.is_symlink() or file_path.is_file():
        file_path.unlink()
    elif file_path.is_dir():
        shutil.rmtree(file_path)


def _count_tree(root: Path) -> tuple[int, int, int]:
    """Return (file_count, directory_count, total_bytes) for a path."""
    if root.is_symlink() or root.is_file():
        try:
            return 1, 0, root.lstat().st_size
        except OSError:
            return 1, 0, 0
    files = 0
    dirs = 0
    total = 0
    for current, dir_names, file_names in os.walk(root):
        dirs += len(dir_names)
        for name in file_names:
            files += 1
            try:
                total += (Path(current) / name).lstat().st_size
            except OSError:
                continue
    return files, dirs, total


def preview_delete(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
    """Describe what a deletion would remove, without deleting anything.

    Used to show the user an approval preview (file count, size, and the
    paths involved) before any destructive operation is approved.
    """
    try:
        target = _resolve_path(path, base)
        base_path = Path(base).resolve() if base else None
        if base_path:
            err = _validate_target(target, base_path)
            if err:
                return {"success": False, "error": err, "exists": False}
        if not target.exists() and not target.is_symlink():
            return {
                "success": False,
                "error": f"Path does not exist: {target}",
                "exists": False,
            }

        is_dir = target.is_dir() and not target.is_symlink()
        files, dirs, total = _count_tree(target)
        entries: list[str] = []
        if is_dir:
            for current, dir_names, file_names in os.walk(target):
                dir_names.sort()
                for name in sorted(file_names):
                    entries.append(str(Path(current) / name))
        return {
            "success": True,
            "error": None,
            "exists": True,
            "path": str(target),
            "is_directory": is_dir,
            "is_project_root": bool(base_path and target == base_path),
            "file_count": files,
            "directory_count": dirs,
            "total_bytes": total,
            "entries": entries[:50],
            "truncated": len(entries) > 50,
        }
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc), "exists": False}


def delete_file(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
    """Delete a single file after backing it up. Returns success/failure."""
    try:
        file_path = _resolve_path(path, base)
        base_path = Path(base).resolve() if base else None
        if base_path:
            err = _validate_target(file_path, base_path)
            if err:
                return {"success": False, "error": err}

        if not file_path.exists() and not file_path.is_symlink():
            return {"success": False, "error": f"File does not exist: {file_path}"}
        if file_path.is_dir() and not file_path.is_symlink():
            return {
                "success": False,
                "error": f"Not a file: {file_path}. Use delete_path for folders.",
            }

        backup = _backup_path(file_path)
        file_path.unlink()
        return {"success": True, "error": None, "backup": backup}
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}


def delete_directory(
    path: str | Path,
    base: str | Path | None = None,
    recursive: bool = True,
) -> dict[str, Any]:
    """Delete a directory (recursively by default) after backing it up.

    Refuses to delete the approved project root itself; use
    :func:`delete_path` with ``allow_project_root=True`` for that case,
    which the approval flow only offers behind a typed confirmation.
    """
    try:
        dir_path = _resolve_path(path, base)
        base_path = Path(base).resolve() if base else None
        if base_path:
            err = _validate_target(dir_path, base_path)
            if err:
                return {"success": False, "error": err}
            if dir_path == base_path:
                return {
                    "success": False,
                    "error": (
                        "Refusing to delete the approved project root with "
                        "delete_directory; use delete_path(allow_project_root=True) "
                        "behind explicit typed confirmation."
                    ),
                }

        if not dir_path.exists():
            return {"success": False, "error": f"Directory does not exist: {dir_path}"}
        if not dir_path.is_dir() or dir_path.is_symlink():
            return {"success": False, "error": f"Not a directory: {dir_path}"}

        if not recursive and any(dir_path.iterdir()):
            return {
                "success": False,
                "error": f"Directory is not empty: {dir_path}",
            }

        files, dirs, total = _count_tree(dir_path)
        backup = _backup_path(dir_path)
        if recursive:
            shutil.rmtree(dir_path)
        else:
            dir_path.rmdir()
        return {
            "success": True,
            "error": None,
            "backup": backup,
            "file_count": files,
            "directory_count": dirs,
            "total_bytes": total,
        }
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}


def delete_path(
    path: str | Path,
    base: str | Path | None = None,
    allow_project_root: bool = False,
) -> dict[str, Any]:
    """Delete a file, folder, or (with explicit opt-in) the project root.

    This is the single entry point the approval flow uses for every
    deletion. Safety rules, enforced here regardless of caller:

    - The target must stay inside the approved project directory.
    - The project root itself is refused unless ``allow_project_root``.
    - Symlinks are removed as links; their targets are never followed.
    - A ``<name>.coding-agent.bak`` backup is created before removal.
    """
    try:
        target = _resolve_path(path, base)
        base_path = Path(base).resolve() if base else None
        if base_path:
            err = _validate_target(target, base_path)
            if err:
                return {"success": False, "error": err}
            if target == base_path and not allow_project_root:
                return {
                    "success": False,
                    "error": (
                        "Refusing to delete the approved project root. "
                        "Pass allow_project_root=True only after the user "
                        "confirms the full project deletion."
                    ),
                }

        if not target.exists() and not target.is_symlink():
            return {"success": False, "error": f"Path does not exist: {target}"}

        is_dir = target.is_dir() and not target.is_symlink()
        files, dirs, total = _count_tree(target)
        backup = _backup_path(target)
        _remove_path(target)
        return {
            "success": True,
            "error": None,
            "backup": backup,
            "is_directory": is_dir,
            "is_project_root": bool(base_path and target == base_path),
            "file_count": files,
            "directory_count": dirs,
            "total_bytes": total,
        }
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
