"""Command-line entry point for the AI Coding Agent."""

from __future__ import annotations

from .graph.builder import graph
from .response_log import reset_response_log


def main() -> None:
    """Run the AI Coding Agent through the LangGraph workflow."""
    reset_response_log()
    initial_state = {
        "user_request": "",
        "project_directory": None,
        "current_file": None,
        "error_message": None,
        "root_cause": None,
        "relevant_code_snippets": [],
        "dependency_info": {},
        "research_results": [],
        "proposed_changes": None,
        "approval_status": "pending",
        "modified_files": [],
        "test_results": None,
        "validation_status": "pending",
        "retry_count": 0,
        "max_retries": 5,
        "execution_status": "running",
    }
    graph.invoke(initial_state)
