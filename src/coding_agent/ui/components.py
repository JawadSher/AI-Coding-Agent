"""Reusable terminal views for headers, status, and concise reports."""

from rich.box import ASCII
from rich.panel import Panel
from rich.text import Text
from rich.console import Group
from .console import console
from .theme_manager import theme_manager


def render_header(project: str, mode: str) -> None:
    content = Text("HashCode", style="primary")
    content.append("  AI Coding Agent | Groq | LangGraph | Python\n", style="muted")
    content.append(
        f"Project: {project}\nMode: {mode.upper()}  Theme: {theme_manager.name.upper()}"
    )
    content.append(
        "\nExit: /exit  |  exit  |  quit  |  q  |  Ctrl+D"
        "\nCommands: /help  /theme  /mode  /status  /clear",
        style="muted",
    )
    console.print(Panel.fit(content, border_style="border", padding=(0, 1), box=ASCII))


def status(message: str, kind: str = "info") -> None:
    from rich.text import Text

    tokens = {
        "success": ("✓", "success"),
        "warning": ("!", "warning"),
        "error": ("✗", "error"),
        "running": ("●", "info"),
        "info": ("|", "info"),
    }
    icon, style = tokens.get(kind, tokens["info"])
    icon = {
        "success": "+",
        "warning": "!",
        "error": "x",
        "running": ">",
        "info": "-",
    }.get(kind, "-")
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


def _truncate(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[:limit] + "\n... diff truncated ..."
