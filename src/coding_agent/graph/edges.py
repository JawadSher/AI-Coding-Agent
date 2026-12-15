"""Conditional edges for the AI coding agent LangGraph workflow."""

from __future__ import annotations

from ..modes import mode_allows_writes
from ..state import AgentState


def route_after_analyze(state: AgentState) -> str:
    """Route after request analysis based on input category."""
    category = state.dependency_info.get("input_category", "request")
    if category == "error":
        return "inspect_project"
    return "inspect_project"


def route_after_inspect(state: AgentState) -> str:
    """Route project inspection toward error analysis or the dynamic tool loop."""
    category = state.dependency_info.get("input_category", "request")
    if category == "error":
        return "investigate_error"
    return "agent_loop"


def route_after_user_input(state: AgentState) -> str:
    """Route after user input — exit if the user chose to quit."""
    if state.execution_status == "exited":
        return "final_report"
    return "analyze_request"


def route_after_investigate(state: AgentState) -> str:
    """Route after error investigation."""
    if state.root_cause:
        return "research_problem"
    return "propose_solution"


def route_after_research(state: AgentState) -> str:
    """Route after research."""
    return "agent_loop"


def route_after_agent_loop(state: AgentState) -> str:
    """Route after the dynamic loop: verify applied changes or fall back to planning."""
    if state.execution_status.startswith("agent_loop_failed"):
        return "final_report"
    if not mode_allows_writes(state.agent_mode):
        return "propose_solution"
    if state.modified_files or state.deleted_paths:
        return "validate_changes"
    return "propose_solution"


def route_after_propose(state: AgentState) -> str:
    """Route after proposing a solution — only build mode may request edits."""
    if state.execution_status.startswith("proposal_failed"):
        return "final_report"
    if not mode_allows_writes(state.agent_mode):
        return "final_report"
    return "request_approval"


def route_after_approval(state: AgentState) -> str:
    """Route after approval — apply changes only in build mode when approved."""
    if not mode_allows_writes(state.agent_mode):
        return "final_report"
    if state.approval_status == "approved":
        return "apply_changes"
    return "final_report"


def route_after_apply(state: AgentState) -> str:
    """Validate only when every approved file operation was applied."""
    if not mode_allows_writes(state.agent_mode):
        return "final_report"
    if state.execution_status.startswith("apply_error"):
        return "final_report"
    return "validate_changes"


def route_after_validate(state: AgentState) -> str:
    """Route after validation — retry or finish."""
    if state.validation_status == "passed":
        if state.pending_tasks:
            return "prepare_next_task"
        return "final_report"
    if state.retry_count >= state.max_retries:
        return "final_report"
    return "propose_solution"
