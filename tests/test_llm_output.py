"""Regression tests for terminal and response-log output behavior."""

from __future__ import annotations

import io
import unittest
import json
import tempfile
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import patch

from coding_agent.llm import LLMClient
from coding_agent.graph.nodes import (
    append_task_summary,
    generate_edit_operations,
    request_approval,
)
from coding_agent.state import AgentState
from coding_agent.tools.terminal import run_tests


class _Delta:
    content = "A detailed model response"


class _Choice:
    delta = _Delta()


class _Event:
    choices = [_Choice()]


class _StreamingCompletion:
    def create(self, **kwargs):
        return iter([_Event()])


class _StreamingGroq:
    def __init__(self, *args, **kwargs):
        self.chat = type("Chat", (), {"completions": _StreamingCompletion()})()


class LLMOutputTests(unittest.TestCase):
    def test_duplicate_insert_lines_operation_is_filtered(self) -> None:
        operations = [
            {
                "operation": "INSERT_LINES",
                "path": "src/table_of_10.py",
                "line_number": 1,
                "content": 'print("table")\n',
                "approval_stage": "insert_content",
                "approval_reason": "Add missing content",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "src" / "table_of_10.py"
            target.parent.mkdir(parents=True)
            target.write_text('print("table")\n', encoding="utf-8")

            state = AgentState(
                project_directory=temp_dir,
                proposed_changes="Add the table script",
            )

            with patch(
                "coding_agent.graph.nodes.LLMClient.chat",
                return_value=json.dumps(operations),
            ):
                planned = generate_edit_operations(state)

        self.assertEqual(planned, [])

    def test_run_tests_falls_back_to_unittest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            tests_directory = Path(temp_dir) / "tests"
            tests_directory.mkdir()

            with (
                patch(
                    "coding_agent.tools.terminal.importlib.util.find_spec",
                    return_value=None,
                ),
                patch(
                    "coding_agent.tools.terminal.run_command",
                    return_value={
                        "stdout": "OK",
                        "stderr": "",
                        "returncode": 0,
                        "error": None,
                    },
                ) as run_command,
            ):
                result = run_tests(temp_dir)

        self.assertEqual(result["returncode"], 0)
        run_command.assert_called_once_with(
            "python -m unittest discover -s tests -v",
            temp_dir,
        )

    def test_task_summary_is_short_and_keeps_recent_steps(self) -> None:
        state = AgentState()
        append_task_summary(state, "Created the table script.")
        append_task_summary(state, "Validation passed successfully.")

        self.assertIn("Created the table script.", state.task_summary)
        self.assertIn("Validation passed successfully.", state.task_summary)

    def test_streaming_response_is_not_printed_to_terminal(self) -> None:
        terminal = io.StringIO()

        with (
            patch("coding_agent.llm.Groq", _StreamingGroq),
            patch("coding_agent.llm.start_streamed_response"),
            patch("coding_agent.llm.append_stream_chunk"),
            patch("coding_agent.llm.finish_streamed_response"),
            redirect_stdout(terminal),
        ):
            client = LLMClient(api_key="test-key")
            response = client.chat(
                [{"role": "user", "content": "Explain"}],
                stream=True,
                log_section="Test",
            )

        self.assertEqual(response, "A detailed model response")
        self.assertEqual(terminal.getvalue(), "")

    def test_existing_create_operation_is_filtered_without_duplicate_approval(
        self,
    ) -> None:
        operations = [
            {
                "operation": "CREATE_FILE",
                "path": "src/table_of_10.py",
                "content": 'print("table")\n',
                "approval_stage": "create_file",
                "approval_reason": "Create the requested table script",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "src" / "table_of_10.py"
            target.parent.mkdir(parents=True)
            target.write_text('print("table")\n', encoding="utf-8")

            state = AgentState(
                project_directory=temp_dir,
                proposed_changes="Create the table script",
            )

            with patch(
                "coding_agent.graph.nodes.LLMClient.chat",
                return_value=json.dumps(operations),
            ):
                planned = generate_edit_operations(state)

        self.assertEqual(planned, [])

    def test_no_duplicate_operations_skip_stage_prompt(self) -> None:
        operations = [
            {
                "operation": "CREATE_FILE",
                "path": "src/table_of_10.py",
                "content": 'print("table")\n',
                "approval_stage": "create_file",
                "approval_reason": "Create the requested table script",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "src" / "table_of_10.py"
            target.parent.mkdir(parents=True)
            target.write_text('print("table")\n', encoding="utf-8")

            state = AgentState(
                project_directory=temp_dir,
                proposed_changes="Create the table script",
            )

            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input") as approval,
            ):
                request_approval(state)

            self.assertEqual(state.approved_operations, [])
            self.assertEqual(state.approval_status, "approved")
            approval.assert_not_called()


if __name__ == "__main__":
    unittest.main()
