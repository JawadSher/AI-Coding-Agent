"""Command-line entry point for the AI Coding Agent."""

from __future__ import annotations

import uuid
from pathlib import Path

from .config import AGENT_MODE, PERMISSION_MODE
from .events import emit_event, set_session_id
from .graph.builder import graph
from .modes import normalize_mode
from .response_log import reset_response_log


def create_initial_state() -> dict[str, object]:
    """Create a fresh state for one coding-agent task."""
    from .ui.prompts import get_mode, has_mode_override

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
        "agent_mode": (
            normalize_mode(get_mode())
            if has_mode_override()
            else normalize_mode(AGENT_MODE)
        ),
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


def _result_value(result: object, key: str, default: object = None) -> object:
    """Read one field from either a dict or an AgentState result."""
    if isinstance(result, dict):
        return result.get(key, default)
    return getattr(result, key, default)


def main() -> None:
    """Run the AI Coding Agent continuously until the developer exits."""
    from .ui import render_header, status
    from .ui.prompts import get_mode, set_mode

    set_mode(normalize_mode(AGENT_MODE))
    render_header(str(Path.cwd()), get_mode())
    thread_id = str(uuid.uuid4())
    set_session_id(thread_id)

    while True:
        reset_response_log()
        # The agent runtime may set its own session ID; restore the CLI session
        # for every task so events from different tasks stay distinguishable.
        set_session_id(thread_id)
        result = graph.invoke(
            create_initial_state(),
            config={"configurable": {"thread_id": thread_id}},
        )
        set_session_id(thread_id)

        execution_status = _result_value(result, "execution_status", "")
        if execution_status == "exited":
            break

        emit_event(
            "final_completion",
            execution_status=execution_status,
            validation_status=_result_value(result, "validation_status", ""),
            agent_mode=_result_value(result, "agent_mode", ""),
            modified_files=_result_value(result, "modified_files", []),
            deleted_paths=_result_value(result, "deleted_paths", []),
        )
        status("Task complete. Starting a fresh task.", "success")
