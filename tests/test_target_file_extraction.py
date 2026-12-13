"""Regression tests for extracting target files from user requests."""

from __future__ import annotations

import unittest
from pathlib import Path

from coding_agent.graph.nodes import extract_target_file, inspect_project
from coding_agent.state import AgentState


class TargetFileExtractionTests(unittest.TestCase):
    def test_extracts_quoted_absolute_windows_path(self) -> None:
        target = r"D:\Coding-Agent\dummy-project\src\calculator.py"
        if not Path(target).is_file():
            self.skipTest("dummy-project calculator not available")

        result = extract_target_file(f'"{target}" read this file and fix the bugs')

        self.assertEqual(result, Path(target).resolve())

    def test_inspect_project_loads_complete_target_file(self) -> None:
        target = r"D:\Coding-Agent\dummy-project\src\calculator.py"
        if not Path(target).is_file():
            self.skipTest("dummy-project calculator not available")

        state = AgentState(
            user_request=f'"{target}" read the content of this file and fix the bugs',
            approval_status="approved",
            dependency_info={"input_category": "request"},
        )
        result = inspect_project(state)

        self.assertEqual(result.current_file, str(Path(target).resolve()))
        self.assertEqual(result.dependency_info["target_file"], str(Path(target).resolve()))
        self.assertTrue(result.relevant_code_snippets)
        self.assertIn("def divide", result.relevant_code_snippets[0])


if __name__ == "__main__":
    unittest.main()
