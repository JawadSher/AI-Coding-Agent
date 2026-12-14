"""Tests for the tool registry."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from coding_agent.tools.registry import REGISTRY


class RegistryTests(unittest.TestCase):
    def test_all_expected_tools_registered(self) -> None:
        expected = {
            "list_directory",
            "find_files",
            "get_project_structure",
            "get_file_metadata",
            "read_file",
            "read_file_lines",
            "search_in_file",
            "search_project",
            "find_function_or_class",
            "detect_language",
            "validate_syntax",
            "check_python_syntax",
            "check_source_syntax",
            "get_file_diff",
            "preview_delete",
            "tavily_search",
            "run_command",
            "run_tests",
            "replace_text",
            "replace_lines",
            "insert_lines",
            "create_file",
            "delete_file",
            "delete_directory",
            "delete_path",
        }
        self.assertEqual(set(REGISTRY.names()), expected)

    def test_every_operation_maps_to_a_tool(self) -> None:
        for operation in (
            "REPLACE_TEXT",
            "REPLACE_LINES",
            "INSERT_LINES",
            "CREATE_FILE",
            "DELETE_FILE",
            "DELETE_PATH",
        ):
            self.assertIsNotNone(REGISTRY.by_operation(operation), operation)

    def test_read_only_tools_have_read_risk(self) -> None:
        for spec in REGISTRY.read_only_tools():
            self.assertEqual(spec.risk, "read", spec.name)
            self.assertTrue(spec.read_only, spec.name)

    def test_openai_tools_shape(self) -> None:
        tools = REGISTRY.openai_tools(read_only_only=True)
        self.assertTrue(tools)
        for tool in tools:
            self.assertEqual(tool["type"], "function")
            function = tool["function"]
            self.assertIn("name", function)
            self.assertIn("description", function)
            self.assertEqual(function["parameters"]["type"], "object")
        names = {tool["function"]["name"] for tool in tools}
        self.assertIn("read_file", names)
        self.assertNotIn("delete_path", names)
        self.assertNotIn("run_command", names)

    def test_dispatch_unknown_tool(self) -> None:
        result = REGISTRY.dispatch("no_such_tool", {})
        self.assertFalse(result["success"])
        self.assertIn("Unknown tool", result["error"])

    def test_dispatch_read_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "hello.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")

            result = REGISTRY.dispatch("read_file", {"path": str(target)})

            self.assertIsNone(result["error"])
            self.assertIn("VALUE = 1", result["content"])

    def test_dispatch_injects_base_for_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "hello.py"
            target.write_text("VALUE = 2\n", encoding="utf-8")

            result = REGISTRY.dispatch("read_file", {"path": "hello.py"}, base=temp_dir)

            self.assertIsNone(result["error"])
            self.assertIn("VALUE = 2", result["content"])


if __name__ == "__main__":
    unittest.main()
