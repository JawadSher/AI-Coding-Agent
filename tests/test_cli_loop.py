"""Regression tests for continuous CLI task sessions."""

from __future__ import annotations

import unittest
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

from coding_agent.cli import create_initial_state, main


class CliLoopTests(unittest.TestCase):
    def test_closed_input_stream_exits_cleanly(self) -> None:
        from coding_agent.graph.nodes import user_input
        from coding_agent.state import AgentState

        state = AgentState()
        with patch("builtins.input", side_effect=EOFError):
            result = user_input(state)

        self.assertEqual(result.execution_status, "exited")
        self.assertEqual(result.user_request, "")

    def test_main_py_adds_src_layout_to_import_path(self) -> None:
        main_py = Path(__file__).resolve().parents[1] / "main.py"
        original_path = list(sys.path)
        try:
            runpy.run_path(str(main_py), run_name="cli_startup_test")
            src_directory = str(Path(__file__).resolve().parents[1] / "src")
            self.assertIn(src_directory, sys.path)
        finally:
            sys.path = original_path

    def test_initial_state_is_fresh_for_each_task(self) -> None:
        first = create_initial_state()
        first["user_request"] = "Fix a bug"
        first["modified_files"] = ["src/example.py"]

        second = create_initial_state()

        self.assertEqual(second["user_request"], "")
        self.assertEqual(second["modified_files"], [])
        self.assertEqual(second["approval_status"], "pending")
        self.assertEqual(second["retry_count"], 0)
        self.assertEqual(second["task_summary"], "")

    def test_main_returns_to_a_fresh_task_after_completion(self) -> None:
        with (
            patch("coding_agent.cli.reset_response_log") as reset_log,
            patch(
                "coding_agent.cli.graph.invoke",
                side_effect=[
                    {"execution_status": "completed"},
                    {"execution_status": "exited"},
                ],
            ) as invoke,
        ):
            main()

        self.assertEqual(invoke.call_count, 2)
        self.assertEqual(reset_log.call_count, 2)


if __name__ == "__main__":
    unittest.main()
