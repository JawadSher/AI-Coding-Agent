"""Command-line entry point for the AI Coding Agent."""

from __future__ import annotations

from .graph.builder import graph


def create_initial_state() -> dict[str, object]:
    """Create a fresh state for one coding-agent task."""
    return {
        "user_request": "",
        "project_directory": None,
        "current_file": None,
        "error_message": None,
        "root_cause": None,
        "relevant_code_snippets": [],
        "dependency_info": {},
        "research_results": [],
        "task_summary": "",
        "pending_tasks": [],
        "proposed_changes": None,
        "approval_status": "pending",
        "planned_operations": [],
        "operation_status": "pending",
        "approved_operations": [],
        "modified_files": [],
        "test_results": None,
        "validation_status": "pending",
        "retry_count": 0,
        "max_retries": 5,
        "execution_status": "running",
    }


def main() -> None:
    """Run the AI Coding Agent continuously until the developer exits."""
    print("AI Coding Agent ready.")

    while True:
        result = graph.invoke(create_initial_state())

        if isinstance(result, dict):
            execution_status = result.get("execution_status", "")
        else:
            execution_status = getattr(result, "execution_status", "")

        if execution_status == "exited":
            break

        print("\nTask complete. Starting a fresh task.")
