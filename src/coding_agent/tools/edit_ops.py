"""File modification tools with safety guards.

Every operation resolves its target against the approved project root (when a
``base`` is supplied), rejects traversal and symlink escapes, keeps a backup
before changing existing files, returns a unified diff before/with the change,
preserves the original encoding and line endings, validates syntax after the
write, and records exact before/after bytes in the active session change
journal so the current session can roll back its own work.
"""

from __future__ import annotations

import difflib
import os
import shutil
from pathlib import Path
from typing import Any

from .change_tracker import get_active_journal
from .formatting import format_document, validate_syntax
from .path_utils import resolve_project_path
from .text_io import (
    TextFile,
    encode_text,
    normalize_newlines,
    read_text_file,
    text_metadata_for_new_content,
    write_bytes_atomic,
)


def _resolve_target(
    path: str | Path,
    base: str | Path | None,
    *,
    follow_symlinks: bool = True,
) -> tuple[Path | None, str | None]:
    """Resolve ``path`` against the approved root and enforce its boundary."""
    return resolve_project_path(path, base, follow_symlinks=follow_symlinks)


def _backup_file(file_path: Path) -> str | None:
    """Preserve the original file before a successful targeted update.

    The canonical name is ``<name>.coding-agent.bak``. If that name already
    exists (e.g. a second edit in the same session), a numbered name is used
    so an earlier safety copy is never overwritten.
    """
    backup_path = file_path.with_name(f"{file_path.name}.coding-agent.bak")
    counter = 1
    while backup_path.exists() or backup_path.is_symlink():
        backup_path = file_path.with_name(
            f"{file_path.name}.coding-agent.{counter}.bak"
        )
        counter += 1
    try:
        shutil.copy2(file_path, backup_path)
        return str(backup_path)
    except OSError:
        return None


def _write_validated(
    file_path: Path,
    proposed: str,
    diff: str,
    *,
    original: TextFile | None = None,
    create: bool = False,
) -> dict[str, Any]:
    """Validate, back up, write, format, and re-validate proposed content.

    Encoding, BOM, and newline convention are taken from ``original`` for
    existing files. New files use UTF-8 and the content's dominant newline.
    Formatting is best-effort and never allowed to leave a syntax error on
    disk: if post-write validation fails, the previous bytes are restored.
    """
    proposed_lf = normalize_newlines(proposed)
    if original is not None:
        encoding = original.encoding
        bom = original.bom
        newline = original.newline
    else:
        encoding, bom, newline = text_metadata_for_new_content(proposed)

    syntax = validate_syntax(file_path, proposed_lf)
    if syntax.get("valid") is False:
        return {
            "success": False,
            "diff": diff,
            "error": syntax.get("error"),
            "validation": syntax,
        }

    backup: str | None = None
    original_bytes: bytes | None = None
    if not create:
        if not file_path.is_file():
            return {
                "success": False,
                "diff": diff,
                "error": f"Not a file: {file_path}",
            }
        try:
            original_bytes = file_path.read_bytes()
        except OSError as exc:
            return {
                "success": False,
                "diff": diff,
                "error": f"Cannot read {file_path} before writing: {exc}",
            }
        backup = _backup_file(file_path)
        if backup is None:
            return {
                "success": False,
                "diff": diff,
                "error": (
                    f"Could not create a backup for {file_path}; refusing to "
                    "modify the file without a safety copy."
                ),
            }

    try:
        write_bytes_atomic(
            file_path,
            encode_text(
                proposed_lf,
                encoding=encoding,
                bom=bom,
                newline=newline,
            ),
        )
    except Exception as exc:  # noqa: BLE001 - keep the original file intact
        if original_bytes is not None:
            try:
                write_bytes_atomic(file_path, original_bytes)
            except OSError:
                pass
        return {
            "success": False,
            "diff": diff,
            "error": f"Failed to write {file_path}: {exc}",
            "backup": backup,
        }

    formatting = format_document(file_path)
    format_warning = None if formatting.get("success") else formatting.get("error")

    # Formatters commonly rewrite files as UTF-8/LF. Re-apply the original
    # encoding/BOM/newline so formatting does not silently change file format.
    try:
        formatted_file = read_text_file(file_path)
        encoded_final = encode_text(
            formatted_file.text,
            encoding=encoding,
            bom=bom,
            newline=newline,
        )
        if file_path.read_bytes() != encoded_final:
            write_bytes_atomic(file_path, encoded_final)
    except Exception as exc:  # noqa: BLE001 - fall back to the raw written bytes
        format_warning = (
            format_warning or f"Could not normalize formatted output: {exc}"
        )

    # Validate after modification (including any formatter output).
    try:
        post_syntax = validate_syntax(file_path, read_text_file(file_path).text)
    except Exception as exc:  # noqa: BLE001
        post_syntax = {"valid": False, "error": str(exc)}
    if post_syntax.get("valid") is False:
        try:
            if create:
                file_path.unlink(missing_ok=True)
            elif original_bytes is not None:
                write_bytes_atomic(file_path, original_bytes)
        except OSError:
            pass
        return {
            "success": False,
            "diff": diff,
            "error": (
                "Post-write syntax validation failed"
                + (f": {post_syntax.get('error')}" if post_syntax.get("error") else ".")
            ),
            "validation": post_syntax,
            "backup": backup,
            "rolled_back": True,
        }

    try:
        final_bytes = file_path.read_bytes()
    except OSError as exc:
        final_bytes = b""
        format_warning = format_warning or f"Could not read final bytes: {exc}"

    journal = get_active_journal()
    if journal is not None:
        if create:
            journal.record_create(file_path, final_bytes, backup=backup)
        elif original_bytes is not None:
            journal.record_modify(
                file_path,
                original_bytes,
                final_bytes,
                backup=backup,
            )

    result: dict[str, Any] = {
        "success": True,
        "diff": diff,
        "error": None,
        "backup": backup,
        "encoding": encoding,
        "newline": newline,
        "syntax": post_syntax,
    }
    if format_warning:
        result["format_warning"] = format_warning
    return result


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
        file_path, error = _resolve_target(path, base)
        if error or file_path is None:
            return {"success": False, "diff": "", "error": error}

        if not file_path.exists():
            return {
                "success": False,
                "diff": "",
                "error": f"File does not exist: {file_path}",
            }
        if not file_path.is_file():
            return {"success": False, "diff": "", "error": f"Not a file: {file_path}"}

        text_file = read_text_file(file_path)
        original = text_file.text
        old_norm = normalize_newlines(old_text)
        new_norm = normalize_newlines(new_text)
        count = original.count(old_norm)
        if count == 0:
            return {
                "success": False,
                "diff": "",
                "error": "old_text not found in file (0 occurrences).",
            }
        if require_exact_match and count > 1:
            return {
                "success": False,
                "diff": "",
                "error": f"old_text appears {count} times; require_exact_match=True but match is not unique.",
            }

        proposed = original.replace(old_norm, new_norm)
        diff = _make_diff(original, proposed, str(file_path))
        return _write_validated(
            file_path,
            proposed,
            diff,
            original=text_file,
        )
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
        file_path, error = _resolve_target(path, base)
        if error or file_path is None:
            return {"success": False, "diff": "", "error": error}

        if not file_path.exists():
            return {
                "success": False,
                "diff": "",
                "error": f"File does not exist: {file_path}",
            }
        if not file_path.is_file():
            return {"success": False, "diff": "", "error": f"Not a file: {file_path}"}

        text_file = read_text_file(file_path)
        lines = text_file.text.splitlines(keepends=True)
        start = max(1, start_line)
        end = min(len(lines), end_line)
        if start > end:
            return {
                "success": False,
                "diff": "",
                "error": f"Invalid line range: {start_line}-{end_line}",
            }

        original = "".join(lines)
        replacement_lines = normalize_newlines(new_content).splitlines(keepends=True)
        if replacement_lines and not replacement_lines[-1].endswith("\n"):
            replacement_lines[-1] += "\n"
        new_lines = lines[: start - 1] + replacement_lines + lines[end:]
        proposed = "".join(new_lines)

        diff = _make_diff(original, proposed, str(file_path))
        return _write_validated(
            file_path,
            proposed,
            diff,
            original=text_file,
        )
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
        file_path, error = _resolve_target(path, base)
        if error or file_path is None:
            return {"success": False, "diff": "", "error": error}

        if not file_path.exists():
            return {
                "success": False,
                "diff": "",
                "error": f"File does not exist: {file_path}",
            }
        if not file_path.is_file():
            return {"success": False, "diff": "", "error": f"Not a file: {file_path}"}

        text_file = read_text_file(file_path)
        lines = text_file.text.splitlines(keepends=True)
        insert_at = max(1, min(line_number, len(lines) + 1))
        insertion = normalize_newlines(content).splitlines(keepends=True)
        if insertion and not insertion[-1].endswith("\n"):
            insertion[-1] += "\n"
        new_lines = lines[: insert_at - 1] + insertion + lines[insert_at - 1 :]

        original = "".join(lines)
        proposed = "".join(new_lines)
        diff = _make_diff(original, proposed, str(file_path))
        return _write_validated(
            file_path,
            proposed,
            diff,
            original=text_file,
        )
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "diff": "", "error": str(exc)}


def create_file(
    path: str | Path, content: str, base: str | Path | None = None
) -> dict[str, Any]:
    """Create a new file, or verify that an existing file already has the exact content."""
    try:
        file_path, error = _resolve_target(path, base)
        if error or file_path is None:
            return {"success": False, "error": error}

        if file_path.exists():
            if not file_path.is_file():
                return {"success": False, "error": f"Not a file: {file_path}"}
            existing = read_text_file(file_path).text
            if existing == normalize_newlines(content):
                return {
                    "success": True,
                    "error": None,
                    "already_present": True,
                }
            return {
                "success": False,
                "error": f"File already exists with different content: {file_path}",
            }

        # Create parent directories if needed. resolve_project_path already
        # verified that the resolved location stays inside the approved base.
        file_path.parent.mkdir(parents=True, exist_ok=True)
        syntax = validate_syntax(file_path, content)
        if syntax.get("valid") is False:
            return {
                "success": False,
                "error": syntax.get("error"),
                "validation": syntax,
            }
        diff = _make_diff("", normalize_newlines(content), str(file_path))
        result = _write_validated(file_path, content, diff, create=True)
        if not result.get("success") and not file_path.exists():
            # Clean up a newly created empty parent directory? Keep parent dirs
            # only when the file itself was not created.
            pass
        return result
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}


def _backup_path(file_path: Path) -> str | None:
    """Preserve a file or directory tree before deletion.

    The backup sits next to the target as ``<name>.coding-agent.bak`` so it
    can be restored by renaming it back. If that name already exists, a
    numbered name is used so an earlier safety copy is never overwritten.
    Returns the backup path or None.
    """
    backup_path = file_path.with_name(f"{file_path.name}.coding-agent.bak")
    counter = 1
    while backup_path.exists() or backup_path.is_symlink():
        backup_path = file_path.with_name(
            f"{file_path.name}.coding-agent.{counter}.bak"
        )
        counter += 1
    try:
        if file_path.is_symlink():
            try:
                os.symlink(os.readlink(file_path), backup_path)
            except OSError, NotImplementedError:
                backup_path.unlink(missing_ok=True)
                return None
        elif file_path.is_dir():
            shutil.copytree(file_path, backup_path, symlinks=True)
        else:
            shutil.copy2(file_path, backup_path, follow_symlinks=False)
        return str(backup_path)
    except OSError, NotImplementedError:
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


def _symlink_info(target: Path) -> tuple[bool, str | None]:
    """Capture symlink state before the link is removed."""
    if not target.is_symlink():
        return False, None
    try:
        return True, os.readlink(target)
    except OSError:
        return True, None


def _record_delete(
    target: Path,
    *,
    backup: str | None,
    is_directory: bool,
    original_bytes: bytes | None = None,
    was_symlink: bool = False,
    link_target: str | None = None,
) -> None:
    """Record an exact deletion in the active session journal, if any."""
    journal = get_active_journal()
    if journal is None:
        return
    journal.record_delete(
        target,
        original_bytes=original_bytes,
        backup=backup,
        is_directory=is_directory,
        was_symlink=was_symlink,
        link_target=link_target,
    )


def preview_delete(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
    """Describe what a deletion would remove, without deleting anything.

    Used to show the user an approval preview (file count, size, and the
    paths involved) before any destructive operation is approved.
    """
    try:
        target, error = _resolve_target(path, base, follow_symlinks=False)
        if error or target is None:
            return {"success": False, "error": error, "exists": False}
        base_path = Path(base).expanduser().resolve() if base else None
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
            "is_symlink": target.is_symlink(),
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
        file_path, error = _resolve_target(path, base, follow_symlinks=False)
        if error or file_path is None:
            return {"success": False, "error": error}

        if not file_path.exists() and not file_path.is_symlink():
            return {"success": False, "error": f"File does not exist: {file_path}"}
        if file_path.is_dir() and not file_path.is_symlink():
            return {
                "success": False,
                "error": f"Not a file: {file_path}. Use delete_path for folders.",
            }

        is_symlink, link_target = _symlink_info(file_path)
        original_bytes = None
        if not is_symlink:
            try:
                original_bytes = file_path.read_bytes()
            except OSError:
                original_bytes = None
        backup = _backup_path(file_path)
        file_path.unlink()
        _record_delete(
            file_path,
            backup=backup,
            is_directory=False,
            original_bytes=original_bytes,
            was_symlink=is_symlink,
            link_target=link_target,
        )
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
        dir_path, error = _resolve_target(path, base, follow_symlinks=False)
        if error or dir_path is None:
            return {"success": False, "error": error}
        base_path = Path(base).expanduser().resolve() if base else None
        if base_path:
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
        _record_delete(dir_path, backup=backup, is_directory=True)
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
        target, error = _resolve_target(path, base, follow_symlinks=False)
        if error or target is None:
            return {"success": False, "error": error}
        base_path = Path(base).expanduser().resolve() if base else None
        if base_path:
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

        is_symlink, link_target = _symlink_info(target)
        is_dir = target.is_dir() and not is_symlink
        original_bytes = None
        if not is_dir and not is_symlink:
            try:
                original_bytes = target.read_bytes()
            except OSError:
                original_bytes = None
        files, dirs, total = _count_tree(target)
        backup = _backup_path(target)
        _remove_path(target)
        _record_delete(
            target,
            backup=backup,
            is_directory=is_dir,
            original_bytes=original_bytes,
            was_symlink=is_symlink,
            link_target=link_target,
        )
        return {
            "success": True,
            "error": None,
            "backup": backup,
            "is_directory": is_dir,
            "is_symlink": is_symlink,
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
        file_path, error = _resolve_target(path, base)
        if error or file_path is None:
            return {"error": error, "diff": ""}
        if not file_path.exists():
            return {"error": f"File does not exist: {file_path}", "diff": ""}
        if not file_path.is_file():
            return {"error": f"Not a file: {file_path}", "diff": ""}

        original = read_text_file(file_path).text
        diff = _make_diff(
            original, normalize_newlines(proposed_content), str(file_path)
        )
        return {"diff": diff, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "diff": ""}


def _make_diff(original: str, proposed: str, filename: str) -> str:
    """Produce a unified diff string between original and proposed content."""
    orig_lines = normalize_newlines(original).splitlines(keepends=True)
    prop_lines = normalize_newlines(proposed).splitlines(keepends=True)
    diff = difflib.unified_diff(
        orig_lines,
        prop_lines,
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
        lineterm="",
    )
    return "".join(diff)
