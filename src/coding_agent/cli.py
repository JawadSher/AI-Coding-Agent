"""Command-line entry point for the AI Coding Agent."""

from __future__ import annotations

import uuid

from .config import AGENT_MODE, PERMISSION_MODE
from .graph.builder import graph
from .modes import normalize_mode
from .response_log import reset_response_log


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
        "approval_receipts": [],
        "modified_files": [],
        "deleted_paths": [],
        "change_summary": [],
        "rollback_result": {},
        "test_results": None,
        "validation_errors": [],
        "validation_status": "pending",
        "verification_steps": [],
        "verification_diff": "",
        "tests_executed": False,
        "tests_status": "not_run",
        "lint_status": "not_configured",
        "lint_results": "",
        "created_files": [],
        "rejected_operations": [],
        "skipped_operations": [],
        "retry_count": 0,
        "max_retries": 5,
        "execution_status": "running",
        "agent_findings": "",
        "agent_steps": 0,
        "permission_mode": PERMISSION_MODE,
        "agent_mode": normalize_mode(AGENT_MODE),
        "session_allowlist": [],
        "project_instructions": "",
        "mentioned_files": [],
        "project_profile": {},
        "project_languages": [],
        "project_frameworks": [],
        "package_managers": [],
        "important_directories": [],
        "test_commands": [],
        "build_commands": [],
        "git_status": "",
        "git_inspected": False,
        "retrieved_code": [],
        "inspected_files": [],
        "context_compactions": 0,
        "context_tokens": 0,
    }


def main() -> None:
    """Run the AI Coding Agent continuously until the developer exits."""
    print("AI Coding Agent ready.")
    thread_id = str(uuid.uuid4())

    while True:
        reset_response_log()
        result = graph.invoke(
            create_initial_state(),
            config={"configurable": {"thread_id": thread_id}},
        )

        if isinstance(result, dict):
            execution_status = result.get("execution_status", "")
        else:
            execution_status = getattr(result, "execution_status", "")

        if execution_status == "exited":
            break

        print("\nTask complete. Starting a fresh task.")
