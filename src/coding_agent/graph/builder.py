"""Assemble the LangGraph workflow for the AI coding agent."""

from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from ..state import AgentState
from . import edges, nodes


def build_graph() -> StateGraph:
    """Build and return the compiled LangGraph workflow."""
    workflow = StateGraph(AgentState)

    # Nodes
    workflow.add_node("user_input", nodes.user_input)
    workflow.add_node("analyze_request", nodes.analyze_request)
    workflow.add_node("inspect_project", nodes.inspect_project)
    workflow.add_node("investigate_error", nodes.investigate_error)
    workflow.add_node("research_problem", nodes.research_problem)
    workflow.add_node("agent_loop", nodes.agent_loop)
    workflow.add_node("propose_solution", nodes.propose_solution)
    workflow.add_node("request_approval", nodes.request_approval)
    workflow.add_node("apply_changes", nodes.apply_changes)
    workflow.add_node("validate_changes", nodes.validate_changes)
    workflow.add_node("prepare_next_task", nodes.prepare_next_task)
    workflow.add_node("final_report", nodes.final_report)

    # Entry point
    workflow.set_entry_point("user_input")

    # Conditional edge after user_input — handle exit
    workflow.add_conditional_edges(
        "user_input",
        edges.route_after_user_input,
        {
            "analyze_request": "analyze_request",
            "final_report": "final_report",
        },
    )

    # Conditional edges
    workflow.add_conditional_edges(
        "analyze_request",
        edges.route_after_analyze,
        {
            "investigate_error": "investigate_error",
            "inspect_project": "inspect_project",
        },
    )
    workflow.add_conditional_edges(
        "investigate_error",
        edges.route_after_investigate,
        {
            "research_problem": "research_problem",
            "propose_solution": "propose_solution",
        },
    )
    workflow.add_conditional_edges(
        "inspect_project",
        edges.route_after_inspect,
        {
            "investigate_error": "investigate_error",
            "agent_loop": "agent_loop",
        },
    )
    workflow.add_edge("research_problem", "agent_loop")
    workflow.add_conditional_edges(
        "agent_loop",
        edges.route_after_agent_loop,
        {
            "propose_solution": "propose_solution",
            "validate_changes": "validate_changes",
            "final_report": "final_report",
        },
    )
    workflow.add_conditional_edges(
        "propose_solution",
        edges.route_after_propose,
        {
            "request_approval": "request_approval",
            "final_report": "final_report",
        },
    )

    workflow.add_conditional_edges(
        "request_approval",
        edges.route_after_approval,
        {
            "apply_changes": "apply_changes",
            "final_report": "final_report",
        },
    )
    workflow.add_conditional_edges(
        "apply_changes",
        edges.route_after_apply,
        {
            "validate_changes": "validate_changes",
            "final_report": "final_report",
        },
    )

    workflow.add_conditional_edges(
        "validate_changes",
        edges.route_after_validate,
        {
            "propose_solution": "propose_solution",
            "prepare_next_task": "prepare_next_task",
            "final_report": "final_report",
        },
    )
    workflow.add_edge("prepare_next_task", "inspect_project")
    workflow.add_edge("final_report", END)

    return workflow.compile(checkpointer=MemorySaver())


graph = build_graph()
