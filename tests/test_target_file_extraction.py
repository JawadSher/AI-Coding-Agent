"""Regression tests for extracting target files from user requests."""

from __future__ import annotations

import unittest
from pathlib import Path

from coding_agent.graph.nodes import (
    extract_mentioned_file,
    extract_target_file,
    inspect_project,
    split_task_request,
)
from coding_agent.graph.edges import route_after_validate
from coding_agent.state import AgentState

REPO_ROOT = Path(__file__).resolve().parents[1]
DUMMY_PROJECT = REPO_ROOT / "dummy-project"


class TargetFileExtractionTests(unittest.TestCase):
    def test_splits_first_and_second_tasks(self) -> None:
        request = (
            "First fix the calculator.py bugs. "
            "Second task is to create a ten table Python file."
        )
        tasks = split_task_request(request)

        self.assertEqual(
            tasks,
            [
                "fix the calculator.py bugs",
                "to create a ten table Python file",
            ],
        )

    def test_resolves_filename_mentioned_without_full_path(self) -> None:
        project = REPO_ROOT
        target = extract_mentioned_file(
            "fix all bugs in calculator.py",
            project,
        )
        self.assertEqual(
            target,
            (project / "dummy-project" / "src" / "calculator.py").resolve(),
        )

    def test_extracts_quoted_absolute_windows_path(self) -> None:
        target = str(DUMMY_PROJECT / "src" / "calculator.py")
        if not Path(target).is_file():
            self.skipTest("dummy-project calculator not available")

        result = extract_target_file(f'"{target}" read this file and fix the bugs')

        self.assertEqual(result, Path(target).resolve())

    def test_inspect_project_loads_complete_target_file(self) -> None:
        target = str(DUMMY_PROJECT / "src" / "calculator.py")
        if not Path(target).is_file():
            self.skipTest("dummy-project calculator not available")

        state = AgentState(
            user_request=f'"{target}" read the content of this file and fix the bugs',
            approval_status="approved",
            dependency_info={"input_category": "request"},
        )
        result = inspect_project(state)

        self.assertEqual(result.current_file, str(Path(target).resolve()))
        self.assertEqual(
            result.dependency_info["target_file"], str(Path(target).resolve())
        )
        self.assertTrue(result.relevant_code_snippets)
        self.assertIn("def divide", result.relevant_code_snippets[0])


if __name__ == "__main__":
    unittest.main()
