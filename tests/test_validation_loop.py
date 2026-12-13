"""Regression tests for validation and retry finalization."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from coding_agent.graph.nodes import validate_changes
from coding_agent.state import AgentState


class ValidationLoopTests(unittest.TestCase):
    def test_valid_python_passes_without_pytest_or_test_files(self) -> None:
        project = Path(r"D:\Coding-Agent\dummy-project")
        target = project / "src" / "calculator.py"
        if not target.is_file():
            self.skipTest("dummy-project calculator not available")

        state = AgentState(
            project_directory=str(project),
            modified_files=["src/calculator.py"],
            approval_status="approved",
            retry_count=0,
            max_retries=5,
        )
        with patch(
            "coding_agent.tools.terminal.run_tests",
            return_value={
                "stdout": "",
                "stderr": "pytest is not installed.",
                "returncode": None,
                "error": "Test runner unavailable",
            },
        ):
            result = validate_changes(state)

        self.assertEqual(result.validation_status, "passed")
        self.assertEqual(result.execution_status, "validated")
        self.assertLessEqual(result.retry_count, 5)

    def test_broken_python_execution_fails_validation(self) -> None:
        project = Path(r"D:\Coding-Agent\dummy-project")
        target = project / "src" / "utils.py"
        if not target.is_file():
            self.skipTest("dummy-project utils not available")

        state = AgentState(
            project_directory=str(project),
            modified_files=["src/utils.py"],
            approval_status="approved",
        )
        result = validate_changes(state)

        self.assertEqual(result.validation_status, "failed")
        self.assertEqual(result.execution_status, "validation_failed")


if __name__ == "__main__":
    unittest.main()
