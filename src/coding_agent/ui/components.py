"""Reusable terminal views for headers, status, and concise reports."""

from pathlib import Path
from rich.box import ASCII
from rich.panel import Panel
from rich.text import Text
from rich.console import Group
from .console import console
from .logo import load_logo
from .theme_manager import theme_manager


def render_header(project: str, mode: str) -> None:
    logo_width = max(1, min(64, console.width - 4))
    logo = (
        load_logo(logo_width) if console.is_terminal and console.color_system else None
    )
    if logo is not None:
        console.print(logo, justify="center")
    else:
        console.print(Text("#hashcode", style="primary"), justify="center")

    project_name = Path(project).name or project
    identity = Text("AI CODING AGENT", style="muted")
    identity.append(
        f"  |  {mode.upper()}  |  {theme_manager.name.upper()}", style="secondary"
    )
    console.print(identity, justify="center")
    console.print(Text(project_name, style="muted"), justify="center")
    console.print(
        Text("/help commands  |  /exit to leave", style="muted"), justify="center"
    )
    console.print()


def status(message: str, kind: str = "info") -> None:
    from rich.text import Text

    tokens = {
        "success": ("+", "success"),
        "warning": ("!", "warning"),
        "error": ("x", "error"),
        "running": (">", "info"),
        "info": ("|", "info"),
    }
    icon, style = tokens.get(kind, tokens["info"])
    text = Text(f"{icon} ", style=style)
    text.append(message)
    console.print(text)


def render_approval(request) -> None:
    target = request.target or next(
        (
            str(request.arguments.get(key, ""))
            for key in ("path", "working_directory", "command", "query")
            if request.arguments.get(key)
        ),
        "",
    )
    lines = [
        f"Operation: {request.operation or request.stage}",
        f"Tool: {request.tool_name or request.stage}",
    ]
    for label, value in (
        ("Target", target),
        ("Risk", request.risk),
        ("Reason", request.reason),
        ("Description", request.description),
    ):
        if value:
            if label == "Reason":
                label = "Reason approval needed"
            lines.append(f"{label}: {value}")
    if request.arguments:
        lines.append("Arguments:")
        lines.extend(
            f"  {key}: {str(value)[:400]}" for key, value in request.arguments.items()
        )
    command = request.arguments.get("command")
    if command:
        lines.append(f"Command: {str(command)[:400]}")
    body = Text("\n".join(lines))
    if request.diff:
        from .formatter import format_diff

        body = Group(
            body,
            Text("\nProposed changes (diff):"),
            format_diff(_truncate(request.diff, 6000)),
        )
    elif request.preview:
        preview = request.preview
        preview_text = (
            f"\nDeletion preview: {preview.get('file_count', 0)} file(s), "
            f"{preview.get('directory_count', 0)} folder(s), "
            f"{preview.get('total_bytes', 0)} bytes\n"
        )
        preview_text += "\n".join(str(x) for x in preview.get("entries", [])[:10])
        body = Group(body, Text(preview_text))
    console.print(
        Panel(body, title="Permission required", border_style="permission", box=ASCII)
    )


def render_error(message: str) -> None:
    console.print(Panel(str(message), title="Error", border_style="error", box=ASCII))


def render_verification(state) -> None:
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    for item in state.verification_steps:
        if item.get("status") in counts:
            counts[item["status"]] += 1
    success = (
        state.validation_status == "passed"
        and counts["failed"] == 0
        and counts["skipped"] == 0
    )
    console.print(
        Panel(
            f"Validation: {state.validation_status}\n"
            f"Checks: {counts['passed']} passed, {counts['failed']} failed, {counts['skipped']} skipped\n"
            f"Tests: {state.tests_status} ({'executed' if state.tests_executed else 'not executed'})\n"
            f"Lint/format: {state.lint_status}\n"
            f"Files created: {len(state.created_files)} | modified: {len(state.modified_files)} | deleted: {len(state.deleted_paths)}",
            title="Task report",
            border_style="success" if success else "warning",
            box=ASCII,
        )
    )


def render_task_summary(state) -> None:
    """Show a concise, readable summary after each task."""
    execution_status = str(state.execution_status or "")
    failure = any(
        execution_status.startswith(prefix)
        for prefix in ("proposal_failed", "agent_loop_failed", "apply_error")
    )
    if failure:
        _, _, detail = execution_status.partition(":")
        title = "Request stopped"
        body = Text(detail.strip() or execution_status, style="error")
        border = "error"
    else:
        title = "Task summary"
        body = Text(
            f"Agent mode: {state.agent_mode}  |  "
            f"Validation: {state.validation_status}",
            style="secondary",
        )
        border = "border"

    changed = (
        len(state.modified_files) + len(state.created_files) + len(state.deleted_paths)
    )
    if changed or failure:
        body = Group(
            body,
            Text(
                f"{len(state.created_files)} created  |  "
                f"{len(state.modified_files)} modified  |  "
                f"{len(state.deleted_paths)} deleted",
                style="muted",
            ),
        )
    if failure and not changed:
        body = Group(body, Text("No files changed.", style="muted"))
    test_execution = "yes" if state.tests_executed else "no"
    body = Group(
        body,
        Text(
            f"Tests executed: {test_execution} (status: {state.tests_status})  |  "
            f"Lint/format: {state.lint_status}",
            style="secondary",
        ),
    )
    if state.tests_executed and state.test_results:
        body = Group(body, Text(_summary_excerpt(state.test_results), style="muted"))
    if state.lint_status == "failed" and state.lint_results:
        body = Group(body, Text(_summary_excerpt(state.lint_results), style="warning"))
    if state.validation_errors:
        error_lines = [str(error) for error in state.validation_errors[:3]]
        body = Group(
            body,
            Text("Issues: " + "  |  ".join(error_lines), style="warning"),
        )
        if len(state.validation_errors) > 3:
            body = Group(
                body,
                Text(
                    f"... and {len(state.validation_errors) - 3} more issues",
                    style="muted",
                ),
            )
    if state.rejected_operations or state.skipped_operations:
        body = Group(
            body,
            Text(
                f"Rejected: {len(state.rejected_operations)}  |  "
                f"Skipped: {len(state.skipped_operations)}",
                style="muted",
            ),
        )
    conflicts = (state.rollback_result or {}).get("conflicts", [])
    if conflicts:
        conflict_text = "; ".join(
            f"Rollback conflict: {item.get('path')} ({item.get('reason')})"
            for item in conflicts[:3]
        )
        body = Group(body, Text(conflict_text, style="warning"))
    if state.rollback_result and not state.rollback_result.get("success", True):
        body = Group(body, Text("Rollback: incomplete", style="warning"))

    console.print(
        Panel(body, title=title, border_style=border, box=ASCII, padding=(0, 1))
    )
    paths = [
        f"{item.get('action', 'changed')} {item.get('path', '')}"
        for item in state.change_summary[:5]
        if isinstance(item, dict) and item.get("path")
    ]
    if paths:
        console.print(Text("Changed: " + "  |  ".join(paths), style="muted"))
        console.print(
            Text(
                "Rollback strategy: undo this session's edits; preserve later user changes.",
                style="muted",
            )
        )
        if len(state.change_summary) > 5:
            console.print(
                Text(f"... and {len(state.change_summary) - 5} more", style="muted")
            )
    console.print(Text("Full details: response.md  |  events.jsonl", style="muted"))


def render_response(message: str, *, heading: str = "") -> None:
    """Render assistant text with restrained chat-style spacing."""
    if heading:
        console.print(Text(heading, style="muted"))
    if message.strip():
        console.print(Text(message.strip(), style="assistant"))


def _summary_excerpt(value: str, limit: int = 180) -> str:
    normalized = " ".join(str(value).split())
    return normalized if len(normalized) <= limit else normalized[: limit - 3] + "..."


def _truncate(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[:limit] + "\n... diff truncated ..."
