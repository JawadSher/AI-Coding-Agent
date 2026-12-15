"""Agent operating modes with distinct capabilities and restrictions.

Permission modes (``ask`` / ``auto`` / ``readonly``) control approval prompts
for side effects. Agent modes are a separate, higher-level concept that
controls *what the agent is allowed to do at all*:

- ``build``   — implement features and modify code (writes follow permission policy)
- ``plan``    — analyze a task and produce an implementation plan (read-only)
- ``explore`` — understand a project and investigate code (strictly read-only)
- ``review``  — review code changes and report problems (no modifications)

Mode restrictions are enforced in the permission engine and in the dynamic
runtime, not merely described in the system prompt.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from .tools.registry import STARTER_TOOL_NAMES

BUILD = "build"
PLAN = "plan"
EXPLORE = "explore"
REVIEW = "review"

AGENT_MODES: tuple[str, ...] = (BUILD, PLAN, EXPLORE, REVIEW)

# Read-only project/file/search/Git inspection tools shared by the non-build
# modes.
_READ_TOOL_NAMES: tuple[str, ...] = (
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
    "git_status",
    "git_diff",
    "git_log",
)

_STATIC_CHECK_TOOL_NAMES: tuple[str, ...] = (
    "validate_syntax",
    "check_python_syntax",
    "check_source_syntax",
)

PLAN_TOOL_NAMES: tuple[str, ...] = (
    *_READ_TOOL_NAMES,
    *_STATIC_CHECK_TOOL_NAMES,
    "get_file_diff",
)

EXPLORE_TOOL_NAMES: tuple[str, ...] = (
    *_READ_TOOL_NAMES,
    *_STATIC_CHECK_TOOL_NAMES,
)

REVIEW_TOOL_NAMES: tuple[str, ...] = (
    *_READ_TOOL_NAMES,
    *_STATIC_CHECK_TOOL_NAMES,
    "get_file_diff",
    "run_tests",
    "run_command",
)


@dataclass(frozen=True)
class AgentMode:
    """Capabilities and restrictions for one agent operating mode."""

    name: str
    title: str
    purpose: str
    offered_tools: tuple[str, ...]
    # ``None`` means every registered tool is available subject to the normal
    # permission policy (write/delete still require approval as configured).
    allowed_tools: tuple[str, ...] | None
    allows_writes: bool
    allows_destructive: bool
    # "all"  -> execution tools subject to permission policy
    # "safe" -> only run_tests and safe validation commands (tests/lint/git diff)
    # "none" -> no execution tools at all
    execute_scope: str
    system_prompt: str


_BUILD_PROMPT = (
    "Agent mode: build.\n"
    "You may read and search code, inspect Git status/diffs/history, create or "
    "edit files, run tests, and inspect diffs. Before modifying files in a Git "
    "repository, inspect existing user changes (git_status/git_diff) and "
    "preserve unrelated work. Every write, destructive operation, and command "
    "remains subject to the runtime permission policy and user approval; "
    "denied calls must not be retried with different arguments. Never commit, "
    "push, or discard unrelated changes without explicit user authorization."
)

_PLAN_PROMPT = (
    "Agent mode: plan (read-only).\n"
    "Analyze the request and produce a concrete implementation plan: goals, "
    "relevant files and symbols, step-by-step changes, risks, and tests to run. "
    "Do not modify files, do not run shell commands, and do not attempt any "
    "destructive action. File writes are denied by the permission engine."
)

_EXPLORE_PROMPT = (
    "Agent mode: explore (strictly read-only).\n"
    "Understand the project structure, dependencies, and the code relevant to "
    "the request. Read files, search code, and analyze dependencies, then report "
    "what you found. Do not modify files or execute commands."
)

_REVIEW_PROMPT = (
    "Agent mode: review (no automatic modifications).\n"
    "Review the relevant changed files and diffs, identify bugs, security "
    "problems, and missing tests, and report concrete findings with file and "
    "line references. You may run tests and safe validation commands (for "
    "example git diff/status, linters, type checks). Do not modify files, do "
    "not run destructive or unrestricted shell commands, and do not attempt "
    "automatic fixes."
)

MODE_DEFINITIONS: dict[str, AgentMode] = {
    BUILD: AgentMode(
        name=BUILD,
        title="Build",
        purpose="Implement features and modify code.",
        offered_tools=tuple(STARTER_TOOL_NAMES),
        allowed_tools=None,
        allows_writes=True,
        allows_destructive=True,
        execute_scope="all",
        system_prompt=_BUILD_PROMPT,
    ),
    PLAN: AgentMode(
        name=PLAN,
        title="Plan",
        purpose="Analyze a task and create an implementation plan.",
        offered_tools=PLAN_TOOL_NAMES,
        allowed_tools=PLAN_TOOL_NAMES,
        allows_writes=False,
        allows_destructive=False,
        execute_scope="none",
        system_prompt=_PLAN_PROMPT,
    ),
    EXPLORE: AgentMode(
        name=EXPLORE,
        title="Explore",
        purpose="Understand an unfamiliar project or investigate code.",
        offered_tools=EXPLORE_TOOL_NAMES,
        allowed_tools=EXPLORE_TOOL_NAMES,
        allows_writes=False,
        allows_destructive=False,
        execute_scope="none",
        system_prompt=_EXPLORE_PROMPT,
    ),
    REVIEW: AgentMode(
        name=REVIEW,
        title="Review",
        purpose="Review code changes and identify problems.",
        offered_tools=REVIEW_TOOL_NAMES,
        allowed_tools=REVIEW_TOOL_NAMES,
        allows_writes=False,
        allows_destructive=False,
        execute_scope="safe",
        system_prompt=_REVIEW_PROMPT,
    ),
}


def normalize_mode(name: str | None) -> str:
    """Normalize a mode name, falling back to ``build`` for unknown values."""
    text = str(name or "").strip().lower()
    if text in MODE_DEFINITIONS:
        return text
    return BUILD


def get_mode(name: str | None) -> AgentMode:
    """Return the definition for an agent mode name."""
    return MODE_DEFINITIONS[normalize_mode(name)]


def mode_tool_names(name: str | None) -> tuple[str, ...]:
    """Return the curated tool names offered to the model in this mode."""
    return get_mode(name).offered_tools


def mode_allows_writes(name: str | None) -> bool:
    """Return True when the mode may perform permission-gated writes."""
    return get_mode(name).allows_writes


def mode_system_prompt(name: str | None) -> str:
    """Return the mode-specific system prompt section."""
    return get_mode(name).system_prompt


def mode_denial_reason(name: str | None) -> str:
    """Return a short user-facing denial for a blocked mode."""
    mode = get_mode(name)
    return (
        f"Agent mode '{mode.name}' does not allow file modifications; "
        "no changes were applied."
    )


def mode_allows_tool(
    mode_name: str | None,
    tool_name: str,
    *,
    permission: str = "read",
    arguments: dict[str, Any] | None = None,
    command_is_safe: bool | None = None,
) -> tuple[bool, str]:
    """Decide whether a tool call is permitted by the agent mode.

    Returns ``(allowed, reason)``. This is independent of the permission
    policy for *how* an allowed side effect is approved; it only decides
    whether the active agent mode may perform this kind of operation at all.
    """
    mode = get_mode(mode_name)
    if mode.allowed_tools is not None and tool_name not in mode.allowed_tools:
        return (
            False,
            f"Tool '{tool_name}' is not available in agent mode '{mode.name}'.",
        )

    risk = str(permission or "read").strip().lower()
    if risk == "write" and not mode.allows_writes:
        return (
            False,
            f"File modifications are not allowed in agent mode '{mode.name}'.",
        )
    if risk == "destructive" and not mode.allows_destructive:
        return (
            False,
            f"Destructive operations are not allowed in agent mode '{mode.name}'.",
        )
    if risk == "execute" and mode.execute_scope != "all":
        if mode.execute_scope == "none":
            return (
                False,
                f"Command execution is not allowed in agent mode '{mode.name}'.",
            )
        if mode.execute_scope == "safe":
            if tool_name == "run_tests":
                return True, ""
            command = ""
            if isinstance(arguments, dict):
                command = str(arguments.get("command") or "")
            if command and command_is_safe:
                return True, ""
            return (
                False,
                "Only approved validation commands (tests, linters, type "
                "checks, and read-only git commands) are allowed in agent "
                f"mode '{mode.name}'.",
            )
    return True, ""


def filter_tools_for_mode(
    tools: Iterable[dict[str, Any]], mode_name: str | None
) -> list[dict[str, Any]]:
    """Restrict offered OpenAI tool definitions to the mode's tool set.

    Build mode passes the caller's tool list through unchanged (it still owns
    the curated subset decision); non-build modes can never expose write,
    destructive, or unrestricted execution tools to the model.
    """
    mode = get_mode(mode_name)
    if mode.name == BUILD:
        return list(tools)
    allowed = set(mode.offered_tools)
    filtered: list[dict[str, Any]] = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        function = tool.get("function")
        name = function.get("name") if isinstance(function, dict) else None
        if name in allowed:
            filtered.append(tool)
    return filtered


__all__ = [
    "AGENT_MODES",
    "BUILD",
    "EXPLORE",
    "EXPLORE_TOOL_NAMES",
    "MODE_DEFINITIONS",
    "PLAN",
    "PLAN_TOOL_NAMES",
    "REVIEW",
    "REVIEW_TOOL_NAMES",
    "AgentMode",
    "filter_tools_for_mode",
    "get_mode",
    "mode_allows_tool",
    "mode_allows_writes",
    "mode_denial_reason",
    "mode_system_prompt",
    "mode_tool_names",
    "normalize_mode",
]
