"""Session-scoped change tracking and rollback for file operations.

A ``.coding-agent.bak`` file is a useful safety net, but it is only a snapshot
and can be overwritten by later edits or confused with unrelated user work.
The change journal records the exact before/after state of every successful
modification made during one agent session so the session can undo its own
changes in reverse order. Rollback verifies that the on-disk content still
matches what the agent wrote; if a user changed the file afterwards, rollback
refuses to overwrite that unrelated work and reports a conflict.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from .text_io import write_bytes_atomic

_ACTIVE_JOURNAL: ContextVar["ChangeJournal | None"] = ContextVar(
    "coding_agent_active_journal", default=None
)


def _sha256(data: bytes | None) -> str | None:
    if data is None:
        return None
    return hashlib.sha256(data).hexdigest()


@dataclass
class FileChange:
    """One exact file-system change made by the current session."""

    path: Path
    action: str  # "created" | "modified" | "deleted"
    original_bytes: bytes | None = None
    written_bytes: bytes | None = None
    backup_path: Path | None = None
    is_directory: bool = False
    was_symlink: bool = False
    link_target: str | None = None

    @property
    def written_sha256(self) -> str | None:
        return _sha256(self.written_bytes) if self.written_bytes is not None else None

    def to_dict(self) -> dict[str, Any]:
        """Return a compact, serializable summary (never includes file bytes)."""
        return {
            "path": str(self.path),
            "action": self.action,
            "backup": str(self.backup_path) if self.backup_path else None,
            "is_directory": self.is_directory,
            "was_symlink": self.was_symlink,
            "written_sha256": self.written_sha256,
        }


@dataclass
class ChangeJournal:
    """Ordered journal of exact changes made during one agent session."""

    changes: list[FileChange] = field(default_factory=list)

    @contextmanager
    def active(self) -> Iterator["ChangeJournal"]:
        token = _ACTIVE_JOURNAL.set(self)
        try:
            yield self
        finally:
            _ACTIVE_JOURNAL.reset(token)

    def record_create(
        self,
        path: str | Path,
        written_bytes: bytes,
        backup: str | Path | None = None,
    ) -> FileChange:
        change = FileChange(
            path=Path(path),
            action="created",
            written_bytes=written_bytes,
            backup_path=Path(backup) if backup else None,
        )
        self.changes.append(change)
        return change

    def record_modify(
        self,
        path: str | Path,
        original_bytes: bytes,
        written_bytes: bytes,
        backup: str | Path | None = None,
    ) -> FileChange:
        change = FileChange(
            path=Path(path),
            action="modified",
            original_bytes=original_bytes,
            written_bytes=written_bytes,
            backup_path=Path(backup) if backup else None,
        )
        self.changes.append(change)
        return change

    def record_delete(
        self,
        path: str | Path,
        *,
        original_bytes: bytes | None = None,
        backup: str | Path | None = None,
        is_directory: bool = False,
        was_symlink: bool = False,
        link_target: str | None = None,
    ) -> FileChange:
        change = FileChange(
            path=Path(path),
            action="deleted",
            original_bytes=original_bytes,
            backup_path=Path(backup) if backup else None,
            is_directory=is_directory,
            was_symlink=was_symlink,
            link_target=link_target,
        )
        self.changes.append(change)
        return change

    def summary(self) -> list[dict[str, Any]]:
        return [change.to_dict() for change in self.changes]

    def clear(self) -> None:
        self.changes.clear()

    def rollback(self) -> dict[str, Any]:
        """Undo journaled changes in reverse order without clobbering conflicts."""
        restored: list[str] = []
        deleted: list[str] = []
        skipped: list[str] = []
        conflicts: list[dict[str, str]] = []
        errors: list[dict[str, str]] = []
        remaining: list[FileChange] = []

        for change in reversed(self.changes):
            path = Path(change.path)
            keep = False
            try:
                if change.action == "created":
                    if not path.exists() and not path.is_symlink():
                        skipped.append(str(path))
                        continue
                    if change.written_bytes is not None:
                        if path.is_symlink() or not path.is_file():
                            conflicts.append(
                                {
                                    "path": str(path),
                                    "reason": "target is no longer the created file",
                                }
                            )
                            keep = True
                            continue
                        try:
                            current = path.read_bytes()
                        except OSError as exc:
                            errors.append({"path": str(path), "error": str(exc)})
                            keep = True
                            continue
                        if _sha256(current) != _sha256(change.written_bytes):
                            conflicts.append(
                                {
                                    "path": str(path),
                                    "reason": "file changed after the agent wrote it",
                                }
                            )
                            keep = True
                            continue
                    if path.is_symlink() or path.is_file():
                        path.unlink()
                    elif path.is_dir():
                        if any(path.iterdir()):
                            conflicts.append(
                                {
                                    "path": str(path),
                                    "reason": "created directory is not empty",
                                }
                            )
                            keep = True
                            continue
                        path.rmdir()
                    deleted.append(str(path))
                    continue

                if change.action == "modified":
                    if change.original_bytes is None:
                        errors.append(
                            {"path": str(path), "error": "missing original content"}
                        )
                        keep = True
                        continue
                    if not path.is_file() or path.is_symlink():
                        conflicts.append(
                            {
                                "path": str(path),
                                "reason": "file was removed after the agent modified it",
                            }
                        )
                        keep = True
                        continue
                    current = path.read_bytes()
                    if change.written_bytes is not None and _sha256(current) != _sha256(
                        change.written_bytes
                    ):
                        conflicts.append(
                            {
                                "path": str(path),
                                "reason": "file changed after the agent modified it",
                            }
                        )
                        keep = True
                        continue
                    write_bytes_atomic(path, change.original_bytes)
                    restored.append(str(path))
                    continue

                if change.action == "deleted":
                    if path.exists() or path.is_symlink():
                        conflicts.append(
                            {
                                "path": str(path),
                                "reason": "path was recreated after the agent deleted it",
                            }
                        )
                        keep = True
                        continue
                    if change.was_symlink and change.link_target is not None:
                        try:
                            os.symlink(change.link_target, path)
                            restored.append(str(path))
                        except OSError as exc:
                            errors.append({"path": str(path), "error": str(exc)})
                            keep = True
                        continue
                    if change.is_directory:
                        if change.backup_path and change.backup_path.is_dir():
                            path.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copytree(change.backup_path, path, symlinks=True)
                            restored.append(str(path))
                        else:
                            errors.append(
                                {
                                    "path": str(path),
                                    "error": "directory backup is unavailable",
                                }
                            )
                            keep = True
                        continue
                    if change.original_bytes is not None:
                        write_bytes_atomic(path, change.original_bytes)
                        restored.append(str(path))
                    elif change.backup_path and change.backup_path.is_file():
                        write_bytes_atomic(path, change.backup_path.read_bytes())
                        restored.append(str(path))
                    else:
                        errors.append(
                            {"path": str(path), "error": "original content unavailable"}
                        )
                        keep = True
                    continue

                errors.append(
                    {"path": str(path), "error": f"unknown action {change.action!r}"}
                )
                keep = True
            except OSError as exc:
                errors.append({"path": str(path), "error": str(exc)})
                keep = True
            finally:
                if keep:
                    remaining.append(change)

        self.changes = list(reversed(remaining))
        return {
            "success": not conflicts and not errors,
            "restored": restored,
            "deleted": deleted,
            "skipped": skipped,
            "conflicts": conflicts,
            "errors": errors,
        }


def get_active_journal() -> ChangeJournal | None:
    """Return the change journal active in this execution context, if any."""
    return _ACTIVE_JOURNAL.get()
