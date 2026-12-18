"""T-004 regression tests for append-only session-safe event logging."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from coding_agent import events
from coding_agent.events import (
    emit_event,
    last_logging_error,
    read_events,
    reset_events,
    reset_session_id,
    set_session_id,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]

_PROCESS_WRITER = """
import sys
from pathlib import Path
from coding_agent import events

events.EVENTS_LOG_PATH = Path(sys.argv[1])
token = events.set_session_id(sys.argv[2])
run_id = events.reset_events()
for index in range(20):
    events.emit_event(
        "process_event",
        worker=sys.argv[2],
        index=index,
        payload="y" * 300,
    )
print(run_id)
"""


class SessionSafeEventLogTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.log_path = Path(self._temp.name) / "events.jsonl"
        path_patch = patch("coding_agent.events.EVENTS_LOG_PATH", self.log_path)
        path_patch.start()
        self.addCleanup(path_patch.stop)
        session_token = set_session_id(None)
        self.addCleanup(reset_session_id, session_token)
        run_token = events._RUN_ID.set(None)
        self.addCleanup(events._RUN_ID.reset, run_token)
        diagnostic_patch = patch.object(events, "_LAST_LOGGING_ERROR", None)
        diagnostic_patch.start()
        self.addCleanup(diagnostic_patch.stop)

    def test_reset_appends_run_markers_without_truncating_prior_events(self) -> None:
        prior = {"type": "external_event", "session_id": "other-session"}
        self.log_path.write_text(json.dumps(prior) + "\n", encoding="utf-8")

        session_token = set_session_id("session-a")
        try:
            run_a = reset_events()
            emit_event("task_event", step=1)
            run_b = reset_events()
            emit_event("task_event", step=2)
        finally:
            reset_session_id(session_token)

        records = read_events(self.log_path)

        self.assertNotEqual(run_a, run_b)
        self.assertEqual(records[0], prior)
        self.assertEqual(
            [record["type"] for record in records[1:]],
            ["run_started", "task_event", "run_started", "task_event"],
        )
        self.assertEqual(
            [record["run_id"] for record in records[1:]],
            [run_a, run_a, run_b, run_b],
        )
        self.assertTrue(
            all(
                record.get("session_id") == "session-a"
                for record in records[1:]
            )
        )
        self.assertEqual(records[2]["step"], 1)
        self.assertEqual(records[-1]["step"], 2)

    def test_concurrent_threads_keep_complete_attributed_lines(self) -> None:
        worker_count = 6
        events_per_worker = 25

        def worker(index: int) -> tuple[int, str]:
            token = set_session_id(f"session-{index}")
            try:
                run_id = reset_events()
                for step in range(events_per_worker):
                    emit_event(
                        "worker_event",
                        worker=index,
                        index=step,
                        payload="x" * 256,
                    )
                return index, run_id
            finally:
                reset_session_id(token)

        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            run_ids = dict(pool.map(worker, range(worker_count)))

        records = read_events(self.log_path)

        self.assertEqual(
            len(records),
            worker_count * (events_per_worker + 1),
        )
        for index, run_id in run_ids.items():
            session = f"session-{index}"
            session_records = [
                record for record in records if record.get("session_id") == session
            ]
            markers = [
                record
                for record in session_records
                if record.get("type") == "run_started"
            ]
            task_events = [
                record
                for record in session_records
                if record.get("type") == "worker_event"
            ]
            self.assertEqual(len(markers), 1)
            self.assertEqual(markers[0]["run_id"], run_id)
            self.assertEqual(len(task_events), events_per_worker)
            self.assertEqual({record["run_id"] for record in task_events}, {run_id})
            self.assertEqual(
                sorted(record["index"] for record in task_events),
                list(range(events_per_worker)),
            )
            self.assertTrue(
                all(len(record["payload"]) == 256 for record in task_events)
            )

    def test_concurrent_processes_append_without_clobbering_or_interleaving(
        self,
    ) -> None:
        sessions = ["process-a", "process-b"]
        processes = [
            subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    _PROCESS_WRITER,
                    str(self.log_path),
                    session,
                ],
                cwd=_REPO_ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            for session in sessions
        ]
        run_ids: dict[str, str] = {}
        for session, process in zip(sessions, processes):
            stdout, stderr = process.communicate(timeout=60)
            self.assertEqual(process.returncode, 0, msg=stderr)
            self.assertEqual(stderr, "")
            run_ids[session] = stdout.strip().splitlines()[-1]

        records = read_events(self.log_path)

        self.assertEqual(len(records), len(sessions) * 21)
        for session, run_id in run_ids.items():
            session_records = [
                record for record in records if record.get("session_id") == session
            ]
            markers = [
                record
                for record in session_records
                if record.get("type") == "run_started"
            ]
            task_events = [
                record
                for record in session_records
                if record.get("type") == "process_event"
            ]
            self.assertEqual(len(markers), 1)
            self.assertEqual(markers[0]["run_id"], run_id)
            self.assertEqual(len(task_events), 20)
            self.assertEqual({record["run_id"] for record in task_events}, {run_id})
            self.assertEqual(
                sorted(record["index"] for record in task_events),
                list(range(20)),
            )
            self.assertTrue(
                all(len(record["payload"]) == 300 for record in task_events)
            )

    def test_read_events_skips_blank_malformed_and_non_object_lines(self) -> None:
        first = {"type": "first_event", "count": 1}
        second = {"type": "second_event", "nested": {"ok": True}}
        self.log_path.write_bytes(
            b"\n"
            + (json.dumps(first) + "\n").encode("utf-8")
            + b'{"type": "truncated"\n'
            + b"[]\n"
            + b'"just a string"\n'
            + b"123\n"
            + b"\xff\xfe\n"
            + b"   \n"
            + json.dumps(second).encode("utf-8")
        )

        self.assertEqual(read_events(self.log_path), [first, second])
        self.assertEqual(
            read_events(Path(self._temp.name) / "missing-events.jsonl"), []
        )
        self.assertEqual(read_events(Path(self._temp.name)), [])

    def test_readonly_log_failure_warns_once_and_exposes_status(self) -> None:
        stderr = io.StringIO()
        permission_error = PermissionError("read-only log directory")
        with patch.object(Path, "open", side_effect=permission_error):
            with redirect_stderr(stderr):
                emit_event("first_failure", secret="must-not-leak")
                emit_event("second_failure")
                reset_events()

        warning = stderr.getvalue()
        self.assertEqual(warning.count("event logging failed"), 1)
        self.assertIn("event logging failed", warning)
        self.assertNotIn("must-not-leak", warning)
        message = last_logging_error()
        self.assertIsNotNone(message)
        self.assertIn("read-only log directory", str(message))
        self.assertIn(str(self.log_path), str(message))
        self.assertEqual(read_events(self.log_path), [])

    def test_log_path_directory_failure_is_nonfatal(self) -> None:
        directory_log = Path(self._temp.name) / "events-directory"
        directory_log.mkdir()
        stderr = io.StringIO()
        with patch("coding_agent.events.EVENTS_LOG_PATH", directory_log):
            with redirect_stderr(stderr):
                emit_event("cannot_write")
                emit_event("still_cannot_write")

        self.assertEqual(stderr.getvalue().count("event logging failed"), 1)
        self.assertIsNotNone(last_logging_error())
        self.assertEqual(read_events(directory_log), [])

    def test_successful_logging_leaves_diagnostic_status_empty(self) -> None:
        reset_events()
        emit_event("ok")

        self.assertIsNone(last_logging_error())
        self.assertTrue(self.log_path.is_file())


if __name__ == "__main__":
    unittest.main()
