"""Tests for the bounded agent tool-loop node."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from coding_agent.graph.nodes import agent_loop
from coding_agent.state import AgentState


class _FakeLLM:
    """Scripted LLMClient stand-in returning queued chat_with_tools replies."""

    def __init__(self, replies: list[dict]) -> None:
        self._replies = list(replies)
        self.calls = 0

    def chat_with_tools(self, messages, tools, **kwargs):
        self.calls += 1
        return self._replies.pop(0)


class AgentLoopTests(unittest.TestCase):
    def test_loop_executes_read_tool_then_summarizes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("def broken():\n    return 1 / 0\n", encoding="utf-8")

            fake = _FakeLLM(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "app.py"}),
                            }
                        ],
                    },
                    {
                        "content": "Found broken() in app.py dividing by zero.",
                        "tool_calls": [],
                    },
                ]
            )

            state = AgentState(
                user_request="fix app.py",
                project_directory=temp_dir,
            )
            with patch("coding_agent.graph.nodes.LLMClient", return_value=fake):
                result = agent_loop(state)

            self.assertEqual(result.execution_status, "agent_loop_complete")
            self.assertEqual(result.agent_loop_outcome, "completed")
            self.assertIn("dividing by zero", result.agent_findings)
            self.assertEqual(result.agent_steps, 2)
            self.assertEqual(fake.calls, 2)

    def test_loop_without_tool_calls_finishes_immediately(self) -> None:
        fake = _FakeLLM([{"content": "Nothing to explore.", "tool_calls": []}])
        state = AgentState(user_request="hello", project_directory=".")

        with patch("coding_agent.graph.nodes.LLMClient", return_value=fake):
            result = agent_loop(state)

        self.assertEqual(result.agent_findings, "Nothing to explore.")
        self.assertEqual(result.agent_steps, 1)
        self.assertEqual(result.agent_loop_outcome, "completed")

    def test_loop_failure_is_reported_without_a_second_provider_request(self) -> None:
        class _Boom:
            def chat_with_tools(self, messages, tools, **kwargs):
                raise RuntimeError("provider unavailable")

        state = AgentState(user_request="fix it", project_directory=".")
        with patch("coding_agent.graph.nodes.LLMClient", return_value=_Boom()):
            result = agent_loop(state)

        self.assertEqual(
            result.execution_status, "agent_loop_failed: provider unavailable"
        )
        self.assertEqual(result.agent_loop_outcome, "failed")
        self.assertEqual(result.agent_findings, "")

    def test_loop_skipped_when_disabled(self) -> None:
        state = AgentState(user_request="fix it", project_directory=".")
        with patch("coding_agent.graph.nodes.AGENT_LOOP_ENABLED", False):
            result = agent_loop(state)

        self.assertEqual(result.execution_status, "agent_loop_skipped")
        self.assertEqual(result.agent_loop_outcome, "skipped")


if __name__ == "__main__":
    unittest.main()
