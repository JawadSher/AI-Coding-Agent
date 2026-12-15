"""Safe, project-scoped Git inspection and restore tools.

The tools always invoke Git with an explicit argument list (never a shell),
operate on the approved project directory, and only expose read-only
inspection plus an explicitly-approved restore that refuses to discard
changes not made by the current agent session.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any

from .change_tracker import FileChange, get_active_journal
from .path_utils import resolve_project_path
from .text_io import decode_bytes

_PROTECTED_PARTS = {".git"}


def _repo_root(base: str | Path | None) -> tuple[Path | None, str | None]:
    root = Path(base).expanduser() if base is not None else Path.cwd()
    try:
        resolved = root.resolve()
    except (OSError, RuntimeError) as exc:
        return None, f"Cannot resolve the project directory: {exc}"
    if not resolved.is_dir():
        return None, f"Project directory does not exist: {resolved}"
    return resolved, None


def _run_git(
    repo: Path,
    arguments: list[str],
    *,
    timeout: int = 15,
    binary: bool = False,
) -> tuple[int, Any, Any, str | None]:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *arguments],
            capture_output=True,
            text=not binary,
            encoding=None if binary else "utf-8",
            errors=None if binary else "replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return (
            -1,
            "" if not binary else b"",
            "",
            (f"Git command timed out after {timeout} seconds."),
        )
    except OSError as exc:
        return -1, "" if not binary else b"", "", f"Git is unavailable: {exc}"
    if binary:
        return result.returncode, result.stdout or b"", result.stderr or b"", None
    return result.returncode, result.stdout or "", result.stderr or "", None


def _first_line(text: str, default: str) -> str:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return lines[0][:300] if lines else default


def _resolve_git_path(
    path: str | Path,
    repo: Path,
    *,
    follow_symlinks: bool = True,
) -> tuple[Path | None, str | None, str | None]:
    resolved, error = resolve_project_path(path, repo, follow_symlinks=follow_symlinks)
    if error or resolved is None:
        return None, None, error
    try:
        relative = resolved.relative_to(repo).as_posix()
    except ValueError:
        return (
            None,
            None,
            f"Access denied: {resolved} is outside the approved project directory.",
        )
    if any(part.lower() in _PROTECTED_PARTS for part in Path(relative).parts):
        return None, None, f"Access denied: '{relative}' is a protected Git path."
    return resolved, relative, None


def _sha256(data: bytes | None) -> str | None:
    if data is None:
        return None
    return hashlib.sha256(data).hexdigest()


def _journal_entries_for(path: Path) -> list[FileChange]:
    journal = get_active_journal()
    if journal is None:
        return []
    entries: list[FileChange] = []
    for candidate in journal.changes:
        try:
            same = Path(candidate.path) == path
        except OSError:
            same = False
        if same:
            entries.append(candidate)
    return entries


def _journal_state_for(path: Path) -> str | None:
    """Return the current on-disk state if it matches the newest journal entry.

    Values: ``"created"``, ``"modified"``, ``"deleted"``, or ``None`` when the
    current path does not match (or has no entry in) the active session
    journal. Earlier entries for the same path are still consulted by callers
    to determine whether the path existed before this session.
    """
    entries = _journal_entries_for(path)
    if not entries:
        return None
    latest = entries[-1]
    if latest.action in {"created", "modified"}:
        if not path.is_file() or path.is_symlink():
            return None
        try:
            current = path.read_bytes()
        except OSError:
            return None
        if _sha256(current) != _sha256(latest.written_bytes):
            return None
        return latest.action
    if latest.action == "deleted":
        if not path.exists() and not path.is_symlink():
            return "deleted"
        return None
    return None


def _equivalent_content(first: bytes, second: bytes) -> bool:
    """Compare content, treating encoding/line-ending differences as equivalent."""
    if first == second:
        return True
    try:
        first_text = decode_bytes(first).text
        second_text = decode_bytes(second).text
    except UnicodeDecodeError, ValueError:
        return False
    return first_text == second_text


def _index_content(repo: Path, relative: str) -> bytes | None:
    code, stdout, _stderr, run_error = _run_git(
        repo, ["show", f":./{relative}"], binary=True
    )
    if run_error or code != 0 or not isinstance(stdout, bytes):
        return None
    return stdout


def _status_for_path(repo: Path, relative: str) -> tuple[str | None, str | None]:
    code, stdout, stderr, run_error = _run_git(
        repo, ["status", "--porcelain", "--", relative]
    )
    if run_error:
        return None, run_error
    if code != 0:
        return None, _first_line(stderr or stdout, "Could not inspect Git status.")
    return stdout, None


def _current_bytes(path: Path) -> bytes | None:
    if path.is_file() and not path.is_symlink():
        try:
            return path.read_bytes()
        except OSError:
            return None
    return None


def _record_git_restore(
    path: Path,
    *,
    before_bytes: bytes | None,
    after_bytes: bytes | None,
) -> None:
    """Record a successful restore in the active session journal, if any."""
    journal = get_active_journal()
    if journal is None:
        return
    if before_bytes is not None and after_bytes is not None:
        if before_bytes != after_bytes:
            journal.record_modify(path, before_bytes, after_bytes)
    elif before_bytes is None and after_bytes is not None:
        journal.record_create(path, after_bytes)
    elif before_bytes is not None and after_bytes is None:
        journal.record_delete(path, original_bytes=before_bytes)


def git_status(base: str | Path | None = None, *, timeout: int = 15) -> dict[str, Any]:
    """Return read-only Git status for the approved project."""
    repo, error = _repo_root(base)
    if error or repo is None:
        return {"success": False, "available": False, "error": error}
    code, stdout, stderr, run_error = _run_git(
        repo, ["status", "--short", "--branch", "--", "."], timeout=timeout
    )
    if run_error:
        return {
            "success": False,
            "available": False,
            "branch": None,
            "changes": [],
            "error": run_error,
        }
    if code != 0:
        return {
            "success": False,
            "available": False,
            "branch": None,
            "changes": [],
            "error": _first_line(stderr or stdout, "Not a Git repository."),
        }

    branch: str | None = None
    changes: list[str] = []
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []
    for raw_line in stdout.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            continue
        if line.startswith("##"):
            branch_text = line[2:].strip()
            branch = (branch_text.split("...")[0].split(" ")[0] or "HEAD").strip()
            continue
        changes.append(line)
        status = line[:2]
        path_text = line[3:].strip() if len(line) > 3 else line.strip()
        if status == "??":
            untracked.append(path_text)
            continue
        if status and status[0] != " ":
            staged.append(path_text)
        if len(status) > 1 and status[1] != " ":
            unstaged.append(path_text)

    summary = f"On branch {branch or 'HEAD'}"
    if changes:
        summary += f", {len(changes)} changed file(s): " + ", ".join(changes[:10])
        if len(changes) > 10:
            summary += f" (+{len(changes) - 10} more)"
    else:
        summary += ", working tree clean"
    return {
        "success": True,
        "available": True,
        "branch": branch,
        "changes": changes,
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
        "clean": not changes,
        "summary": summary,
        "error": None,
    }


def git_diff(
    base: str | Path | None = None,
    path: str | Path | None = None,
    staged: bool = False,
    context_lines: int = 3,
    *,
    timeout: int = 15,
) -> dict[str, Any]:
    """Return a read-only unified Git diff for the project or one file."""
    repo, error = _repo_root(base)
    if error or repo is None:
        return {"success": False, "diff": "", "error": error}

    arguments = ["diff", f"--unified={max(0, int(context_lines))}"]
    relative: str | None = None
    if staged:
        arguments.append("--cached")
    if path is not None and str(path).strip():
        resolved, relative, path_error = _resolve_git_path(str(path).strip(), repo)
        if path_error or resolved is None:
            return {"success": False, "diff": "", "error": path_error}
        arguments.extend(["--", relative or "."])
    else:
        arguments.extend(["--", "."])

    code, stdout, stderr, run_error = _run_git(repo, arguments, timeout=timeout)
    if run_error:
        return {"success": False, "diff": "", "error": run_error}
    if code != 0:
        return {
            "success": False,
            "diff": "",
            "error": _first_line(stderr or stdout, "git diff failed."),
        }
    return {
        "success": True,
        "diff": stdout,
        "staged": bool(staged),
        "path": relative,
        "error": None,
    }


def git_log(
    base: str | Path | None = None,
    max_count: int = 10,
    path: str | Path | None = None,
    *,
    timeout: int = 15,
) -> dict[str, Any]:
    """Return recent read-only Git log entries for the project."""
    repo, error = _repo_root(base)
    if error or repo is None:
        return {"success": False, "entries": [], "raw": "", "error": error}

    try:
        count = max(1, min(100, int(max_count)))
    except TypeError, ValueError:
        count = 10
    arguments = ["log", "--oneline", "-n", str(count)]
    relative: str | None = None
    if path is not None and str(path).strip():
        resolved, relative, path_error = _resolve_git_path(str(path).strip(), repo)
        if path_error or resolved is None:
            return {
                "success": False,
                "entries": [],
                "raw": "",
                "error": path_error,
            }
        arguments.extend(["--", relative or "."])
    else:
        arguments.extend(["--", "."])

    code, stdout, stderr, run_error = _run_git(repo, arguments, timeout=timeout)
    if run_error:
        return {"success": False, "entries": [], "raw": "", "error": run_error}
    if code != 0:
        return {
            "success": False,
            "entries": [],
            "raw": "",
            "error": _first_line(stderr or stdout, "git log failed."),
        }
    entries = [line for line in stdout.splitlines() if line.strip()]
    return {
        "success": True,
        "entries": entries,
        "raw": stdout,
        "count": len(entries),
        "path": relative,
        "error": None,
    }


def _refusal(relative: str, reason: str) -> dict[str, Any]:
    return {
        "success": False,
        "restored": False,
        "path": relative,
        "error": (
            f"Refusing to restore '{relative}' because {reason} would discard "
            "unrelated user changes. Review git_diff first, use the session "
            "rollback for agent changes, or pass allow_unrelated=True only with "
            "explicit user approval."
        ),
    }


def git_restore(
    base: str | Path | None = None,
    path: str | Path = "",
    allow_unrelated: bool = False,
    *,
    timeout: int = 15,
) -> dict[str, Any]:
    """Restore one project file from the Git index, safely.

    The tool refuses to overwrite changes that were not made by the current
    agent session. ``allow_unrelated=True`` is an explicit, permission-gated
    opt-in for a user-approved restore of their own changes.
    """
    repo, error = _repo_root(base)
    if error or repo is None:
        return {"success": False, "restored": False, "error": error}

    raw_path = str(path or "").strip()
    if not raw_path or raw_path in {".", "./", ".\\"}:
        return {
            "success": False,
            "restored": False,
            "error": (
                "git_restore requires one explicit project-relative file path; "
                "refusing to restore the whole project."
            ),
        }
    resolved, relative, path_error = _resolve_git_path(
        raw_path, repo, follow_symlinks=False
    )
    if path_error or resolved is None or relative in {None, "", "."}:
        return {
            "success": False,
            "restored": False,
            "error": path_error or "Invalid restore target.",
        }

    status_out, status_error = _status_for_path(repo, relative)
    if status_error is not None:
        return {
            "success": False,
            "restored": False,
            "path": relative,
            "error": status_error,
        }
    assert status_out is not None
    if not status_out.strip():
        return {
            "success": True,
            "restored": False,
            "already_clean": True,
            "path": relative,
            "error": None,
        }

    entries = _journal_entries_for(resolved)
    origin = entries[0] if entries else None
    agent_state = _journal_state_for(resolved)
    is_untracked = status_out.lstrip().startswith("??")
    net_created = origin is not None and origin.action == "created"

    if net_created and agent_state in {"created", "modified"} and is_untracked:
        if not resolved.is_file() or resolved.is_symlink():
            return {
                "success": False,
                "restored": False,
                "path": relative,
                "error": "The agent-created path is no longer a regular file.",
            }
        before_bytes = _current_bytes(resolved)
        try:
            resolved.unlink()
        except OSError as exc:
            return {
                "success": False,
                "restored": False,
                "path": relative,
                "error": f"Could not remove the agent-created file: {exc}",
            }
        _record_git_restore(resolved, before_bytes=before_bytes, after_bytes=None)
        return {
            "success": True,
            "restored": True,
            "renamed": False,
            "path": relative,
            "method": "removed_agent_created_untracked_file",
            "error": None,
        }

    if not allow_unrelated:
        if agent_state is None or origin is None:
            return _refusal(
                relative,
                "it contains changes not made by the current agent session",
            )
        if net_created:
            # Agent-created file was staged or otherwise altered in the index.
            return _refusal(
                relative,
                "its index state changed after the agent created it",
            )
        if origin.action not in {"modified", "deleted"}:
            return _refusal(
                relative,
                "the session record does not prove the current change came "
                "from this agent",
            )
        original_bytes = origin.original_bytes
        if original_bytes is None:
            return _refusal(
                relative,
                "the original content is unavailable for verification",
            )
        index_bytes = _index_content(repo, relative)
        if index_bytes is None:
            return _refusal(
                relative,
                "there is no tracked content in the Git index to restore",
            )
        if not _equivalent_content(original_bytes, index_bytes):
            return _refusal(
                relative,
                "the file had pre-existing changes not made by the current "
                "agent session",
            )

    before_bytes = _current_bytes(resolved)
    code, stdout, stderr, run_error = _run_git(
        repo, ["restore", "--worktree", "--", relative], timeout=timeout
    )
    if run_error:
        return {
            "success": False,
            "restored": False,
            "path": relative,
            "error": run_error,
        }
    if code != 0:
        return {
            "success": False,
            "restored": False,
            "path": relative,
            "error": _first_line(stderr or stdout, "git restore failed."),
        }
    after_bytes = _current_bytes(resolved)
    _record_git_restore(resolved, before_bytes=before_bytes, after_bytes=after_bytes)
    return {
        "success": True,
        "restored": True,
        "path": relative,
        "method": "git_restore",
        "error": None,
    }
