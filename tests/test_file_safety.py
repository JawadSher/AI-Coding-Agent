"""Phase 7 tests for path safety, encoding preservation, and rollback."""

from __future__ import annotations

import codecs
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.graph.nodes import (
    apply_changes,
    final_report,
    prepare_next_task,
    rollback_changes,
)
from coding_agent.permissions import PermissionPolicy
from coding_agent.runtime import AgentSession, ToolCall, execute_tool_call
from coding_agent.state import AgentState
from coding_agent.tools import edit_ops, file_ops, text_io
from coding_agent.tools.change_tracker import ChangeJournal
from coding_agent.tools.path_utils import resolve_project_path
from coding_agent.tools.registry import REGISTRY


def _make_symlink(target: Path, link: Path, *, is_directory: bool = False) -> bool:
    try:
        os.symlink(target, link, target_is_directory=is_directory)
        return True
    except OSError, NotImplementedError, AttributeError:
        pass
    if is_directory and sys.platform == "win32":
        # Junctions can be created without administrator/developer privileges
        # and are still a filesystem reparse point that the resolver must follow.
        completed = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            check=False,
        )
        return completed.returncode == 0 and link.exists()
    return False


class PathBoundaryTests(unittest.TestCase):
    def test_resolve_project_path_rejects_traversal_and_outside_absolute(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            project = Path(temp_dir).resolve()
            outside = Path(outside_dir) / "outside.txt"
            outside.write_text("do not touch\n", encoding="utf-8")

            resolved, error = resolve_project_path("../outside.txt", project)
            self.assertIsNone(resolved)
            self.assertIn("outside the approved project", error)

            resolved, error = resolve_project_path(outside, project)
            self.assertIsNone(resolved)
            self.assertIn("outside the approved project", error)

            resolved, error = resolve_project_path("src/../inside.txt", project)
            self.assertIsNone(error)
            self.assertEqual(resolved, project / "inside.txt")

    def test_symlinked_file_escape_is_rejected_for_reads_and_edits(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            project = Path(temp_dir).resolve()
            outside = Path(outside_dir) / "secret.txt"
            outside.write_text("secret value\n", encoding="utf-8")
            link = project / "link.txt"
            if not _make_symlink(outside, link):
                self.skipTest("symlink creation is not permitted on this system")

            resolved, error = resolve_project_path("link.txt", project)
            self.assertIsNone(resolved)
            self.assertIn("outside the approved project", error)

            read = file_ops.read_file("link.txt", base=project)
            self.assertTrue(read["error"])
            self.assertEqual(read["content"], "")
            self.assertIn("outside the approved project", read["error"])

            edited = edit_ops.replace_text(
                "link.txt", "secret value", "changed", base=project
            )
            self.assertFalse(edited["success"])
            self.assertEqual(outside.read_text(encoding="utf-8"), "secret value\n")

    def test_symlinked_parent_directory_escape_is_rejected(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            project = Path(temp_dir).resolve()
            outside_dir_path = Path(outside_dir).resolve()
            link_dir = project / "linked"
            if not _make_symlink(outside_dir_path, link_dir, is_directory=True):
                self.skipTest("directory symlink/junction creation is not permitted")
            if link_dir.is_junction() if hasattr(link_dir, "is_junction") else False:
                self.addCleanup(lambda: link_dir.exists() and os.rmdir(link_dir))

            resolved, error = resolve_project_path("linked/new.py", project)
            self.assertIsNone(resolved)
            self.assertIn("outside the approved project", error)

            created = edit_ops.create_file("linked/new.py", "VALUE = 1\n", base=project)
            self.assertFalse(created["success"])
            self.assertFalse((outside_dir_path / "new.py").exists())

            listed = file_ops.search_project("linked", "VALUE", base=project)
            self.assertTrue(listed["error"])

    def test_deleting_symlink_removes_link_not_target(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            project = Path(temp_dir).resolve()
            outside = Path(outside_dir) / "outside.txt"
            outside.write_text("keep me\n", encoding="utf-8")
            link = project / "link.txt"
            if not _make_symlink(outside, link):
                self.skipTest("symlink creation is not permitted on this system")

            result = edit_ops.delete_path("link.txt", base=project)

            self.assertTrue(result["success"], result)
            self.assertFalse(link.exists() or link.is_symlink())
            self.assertTrue(outside.is_file())
            self.assertEqual(outside.read_text(encoding="utf-8"), "keep me\n")


class EditSafetyTests(unittest.TestCase):
    def test_missing_targets_and_invalid_content_are_rejected_before_write(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            missing = edit_ops.replace_text("missing.txt", "old", "new", base=project)
            self.assertFalse(missing["success"])
            self.assertFalse((project / "missing.txt").exists())

            invalid_create = edit_ops.create_file(
                "broken.py", "def broken(:\n", base=project
            )
            self.assertFalse(invalid_create["success"])
            self.assertFalse((project / "broken.py").exists())

            target = project / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            invalid_edit = edit_ops.replace_text(
                "app.py", "VALUE = 1", "def broken(:", base=project
            )
            self.assertFalse(invalid_edit["success"])
            self.assertIn("syntax", invalid_edit["error"].lower())
            self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 1\n")
            self.assertIn("broken", invalid_edit["diff"])

    def test_edit_creates_numbered_backups_and_returns_diff(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "notes.txt"
            target.write_text("one\n", encoding="utf-8")

            first = edit_ops.replace_text("notes.txt", "one", "two", base=project)
            self.assertTrue(first["success"])
            self.assertIn("-one", first["diff"])
            self.assertIn("+two", first["diff"])
            first_backup = project / "notes.txt.coding-agent.bak"
            self.assertTrue(first_backup.is_file())
            self.assertEqual(first_backup.read_text(encoding="utf-8"), "one\n")

            second = edit_ops.replace_text("notes.txt", "two", "three", base=project)
            self.assertTrue(second["success"])
            second_backup = project / "notes.txt.coding-agent.1.bak"
            self.assertTrue(second_backup.is_file())
            self.assertEqual(second_backup.read_text(encoding="utf-8"), "two\n")
            self.assertEqual(first_backup.read_text(encoding="utf-8"), "one\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "three\n")

    def test_preserves_utf8_bom_and_crlf(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "config.txt"
            target.write_bytes(codecs.BOM_UTF8 + b"VALUE = 1\r\nNEXT = 2\r\n")

            result = edit_ops.replace_text(
                "config.txt", "VALUE = 1", "VALUE = 9", base=project
            )

            self.assertTrue(result["success"], result)
            data = target.read_bytes()
            self.assertTrue(data.startswith(codecs.BOM_UTF8))
            decoded = data[len(codecs.BOM_UTF8) :].decode("utf-8")
            self.assertEqual(decoded, "VALUE = 9\r\nNEXT = 2\r\n")
            self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))

    def test_preserves_utf16_bom_and_crlf(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "utf16.txt"
            target.write_bytes(codecs.BOM_UTF16_LE + "café = 1\r\n".encode("utf-16-le"))

            result = edit_ops.replace_text(
                "utf16.txt", "café = 1", "café = 2", base=project
            )

            self.assertTrue(result["success"], result)
            data = target.read_bytes()
            self.assertTrue(data.startswith(codecs.BOM_UTF16_LE))
            payload = data[len(codecs.BOM_UTF16_LE) :]
            self.assertEqual(payload.decode("utf-16-le"), "café = 2\r\n")

    def test_preserves_cp1252_and_latin1_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "legacy.txt"
            target.write_bytes("nom = café\r\n".encode("cp1252"))

            result = edit_ops.replace_text("legacy.txt", "café", "naïve", base=project)

            self.assertTrue(result["success"], result)
            self.assertEqual(target.read_bytes().decode("cp1252"), "nom = naïve\r\n")

        decoded = text_io.decode_bytes(b"a\x81b\r\n")
        self.assertEqual(decoded.encoding, "latin-1")
        self.assertEqual(decoded.text, "a\x81b\n")
        self.assertEqual(decoded.newline, "\r\n")
        self.assertEqual(
            text_io.encode_text(
                decoded.text, encoding=decoded.encoding, newline=decoded.newline
            ),
            b"a\x81b\r\n",
        )

    def test_post_write_validation_failure_restores_original_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "app.py"
            original = b"VALUE = 1\n"
            target.write_bytes(original)

            def corrupt(path: Path, base=None) -> dict:
                Path(path).write_text("def broken(:\n", encoding="utf-8")
                return {"success": True, "error": None}

            with patch(
                "coding_agent.tools.edit_ops.format_document",
                side_effect=corrupt,
            ):
                result = edit_ops.replace_text(
                    "app.py", "VALUE = 1", "VALUE = 2", base=project
                )

            self.assertFalse(result["success"])
            self.assertTrue(result.get("rolled_back"))
            self.assertIn("Post-write syntax validation failed", result["error"])
            self.assertEqual(target.read_bytes(), original)


class ChangeJournalTests(unittest.TestCase):
    def test_journal_rolls_back_create_modify_delete_in_reverse_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            modify = project / "modify.txt"
            delete = project / "delete.txt"
            original_modify = codecs.BOM_UTF8 + b"alpha\r\nbeta\r\n"
            original_delete = "delete me\n".encode("utf-8")
            modify.write_bytes(original_modify)
            delete.write_bytes(original_delete)

            journal = ChangeJournal()
            with journal.active():
                self.assertTrue(
                    edit_ops.replace_text("modify.txt", "alpha", "gamma", base=project)[
                        "success"
                    ]
                )
                self.assertTrue(
                    edit_ops.replace_text("modify.txt", "gamma", "delta", base=project)[
                        "success"
                    ]
                )
                self.assertTrue(
                    edit_ops.create_file("created.txt", "new file\n", base=project)[
                        "success"
                    ]
                )
                self.assertTrue(
                    edit_ops.delete_file("delete.txt", base=project)["success"]
                )

            self.assertEqual(
                [change.action for change in journal.changes],
                ["modified", "modified", "created", "deleted"],
            )
            self.assertTrue((project / "created.txt").is_file())
            self.assertFalse(delete.exists())

            result = journal.rollback()

            self.assertTrue(result["success"], result)
            self.assertEqual(modify.read_bytes(), original_modify)
            self.assertFalse((project / "created.txt").exists())
            self.assertEqual(delete.read_bytes(), original_delete)
            self.assertEqual(journal.changes, [])

    def test_rollback_preserves_user_changes_made_after_agent_edit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "notes.txt"
            target.write_text("original\n", encoding="utf-8")

            journal = ChangeJournal()
            with journal.active():
                result = edit_ops.replace_text(
                    "notes.txt", "original", "agent", base=project
                )
                self.assertTrue(result["success"])

            target.write_text("user edited later\n", encoding="utf-8")
            rollback = journal.rollback()

            self.assertFalse(rollback["success"])
            self.assertEqual(len(rollback["conflicts"]), 1)
            self.assertIn(str(target), rollback["conflicts"][0]["path"])
            self.assertEqual(target.read_text(encoding="utf-8"), "user edited later\n")
            self.assertEqual(len(journal.changes), 1)

    def test_structured_rollback_node_undoes_session_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "notes.txt"
            target.write_text("before\n", encoding="utf-8")
            journal = ChangeJournal()
            with journal.active():
                edit_ops.replace_text("notes.txt", "before", "after", base=project)
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["notes.txt"],
                change_journal=journal,
                change_summary=journal.summary(),
            )

            result = rollback_changes(state)

            self.assertTrue(result.rollback_result["success"])
            self.assertEqual(result.execution_status, "rolled_back")
            self.assertEqual(target.read_text(encoding="utf-8"), "before\n")
            self.assertEqual(result.modified_files, [])
            self.assertEqual(result.change_summary, [])

    def test_change_journal_round_trips_through_checkpoint_serde(self) -> None:
        from coding_agent.graph.builder import graph

        journal = ChangeJournal()
        journal.record_modify(Path("app.py"), b"old\n", b"new\n")
        serde = graph.checkpointer.serde

        type_name, payload = serde.dumps_typed(journal)
        restored = serde.loads_typed((type_name, payload))

        self.assertIsInstance(restored, ChangeJournal)
        self.assertEqual(restored.changes[0].original_bytes, b"old\n")
        self.assertEqual(restored.changes[0].written_bytes, b"new\n")

    def test_prepare_next_task_keeps_session_journal(self) -> None:
        journal = ChangeJournal()
        state = AgentState(
            user_request="first",
            pending_tasks=["second"],
            change_journal=journal,
            change_summary=[],
        )

        result = prepare_next_task(state)

        self.assertIs(result.change_journal, journal)


class RuntimeRollbackTests(unittest.TestCase):
    def test_runtime_tool_calls_are_journaled_and_rolled_back(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            existing = project / "app.py"
            existing.write_text("VALUE = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            policy = PermissionPolicy(mode="auto")

            create_result = execute_tool_call(
                ToolCall(
                    id="1",
                    name="create_file",
                    arguments={"path": "new_module.py", "content": "VALUE = 3\n"},
                ),
                registry=REGISTRY,
                policy=policy,
                project_dir=temp_dir,
                session=session,
            )
            edit_result = execute_tool_call(
                ToolCall(
                    id="2",
                    name="replace_text",
                    arguments={
                        "path": "app.py",
                        "old_text": "VALUE = 1",
                        "new_text": "VALUE = 2",
                    },
                ),
                registry=REGISTRY,
                policy=policy,
                project_dir=temp_dir,
                session=session,
            )

            self.assertTrue(create_result["success"], create_result)
            self.assertTrue(edit_result["success"], edit_result)
            self.assertTrue((project / "new_module.py").is_file())
            self.assertIn("VALUE = 2", existing.read_text(encoding="utf-8"))
            self.assertEqual(len(session.change_journal.changes), 2)

            rollback = session.rollback_changes()

            self.assertTrue(rollback["success"], rollback)
            self.assertFalse((project / "new_module.py").exists())
            self.assertEqual(existing.read_text(encoding="utf-8"), "VALUE = 1\n")


class ApplySafetyTests(unittest.TestCase):
    def test_failed_apply_batch_rolls_back_partially_applied_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            state = AgentState(
                project_directory=temp_dir,
                permission_mode="auto",
                approval_status="approved",
                approved_operations=[
                    {
                        "operation": "CREATE_FILE",
                        "path": "good.txt",
                        "content": "ok\n",
                        "approval_stage": "create_file",
                        "approval_reason": "Create a good file",
                    },
                    {
                        "operation": "CREATE_FILE",
                        "path": "bad.py",
                        "content": "def broken(:\n",
                        "approval_stage": "create_file",
                        "approval_reason": "Create a file with invalid syntax",
                    },
                ],
            )

            result = apply_changes(state)

            self.assertTrue(result.execution_status.startswith("apply_error:"))
            self.assertFalse((project / "good.txt").exists())
            self.assertFalse((project / "bad.py").exists())
            self.assertTrue(result.validation_errors)
            self.assertTrue(result.rollback_result.get("success"))
            self.assertEqual(result.modified_files, [])

    def test_final_report_prints_validation_errors_and_rollback_strategy(self) -> None:
        state = AgentState(
            validation_status="failed",
            validation_errors=["bad.py: Syntax error"],
            change_summary=[{"action": "modified", "path": "bad.py", "backup": None}],
        )
        output = io.StringIO()
        with redirect_stdout(output):
            final_report(state)
        text = output.getvalue()
        self.assertIn("bad.py: Syntax error", text)
        self.assertIn("Rollback strategy", text)
        self.assertIn("modified bad.py", text)


if __name__ == "__main__":
    unittest.main()
