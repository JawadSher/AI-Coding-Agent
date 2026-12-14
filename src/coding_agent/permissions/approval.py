"""Interactive approval workflow for side-effecting tool calls.

The approval layer only ever runs after :mod:`coding_agent.permissions.engine`
has classified a call as ``ask``. It shows the user every relevant detail and
returns an explicit outcome. The model can never approve its own call: the only
input source is the human-facing ``input`` callable.
"""

from __future__ import annotations

import builtins
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .rules import ASK

ONCE = "once"
SESSION = "session"
REJECTED = "rejected"

_APPROVE_WORDS = {"y", "yes", "approve", "approved"}
_SESSION_WORDS = {"always", "session", "allow-session", "allow_session"}
_DELETE_STAGES = {"delete_file", "delete_folder", "delete_project"}


@dataclass
class ApprovalRequest:
    """Everything the user should see before approving one operation."""

    stage: str
    tool_name: str
    operation: str = ""
    description: str = ""
    target: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    preview: dict[str, Any] | None = None
    project_dir: str | Path | None = None
    diff: str = ""
    risk: str = ""
    decision: str = ASK


@dataclass(frozen=True)
class ApprovalOutcome:
    """Result of one approval prompt."""

    approved: bool
    scope: str = REJECTED
    reason: str = ""

    def __bool__(self) -> bool:
        return self.approved


class ApprovalManager:
    """Render approval prompts and collect one-time/session decisions."""

    def __init__(
        self,
        *,
        allow_session_approval: bool = True,
    ) -> None:
        self.allow_session_approval = allow_session_approval

    def prompt(
        self,
        request: ApprovalRequest,
        *,
        input_fn: Callable[[str], str] | None = None,
    ) -> ApprovalOutcome:
        """Show the approval details and return an explicit outcome."""
        self._render(request)
        ask = input_fn or builtins.input

        if request.stage in _DELETE_STAGES or (
            request.preview is not None and request.preview.get("is_project_root")
        ):
            approved = self._confirm_deletion(request, ask)
            return ApprovalOutcome(
                approved=approved,
                scope=ONCE if approved else REJECTED,
                reason="" if approved else "Deletion was not confirmed.",
            )

        try:
            answer = ask(
                f"\nApprove this {request.stage.replace('_', ' ')} stage? "
                "(yes/no — type 'always' to allow this tool for the session): "
            )
        except EOFError:
            return ApprovalOutcome(False, REJECTED, "Input closed before approval.")
        normalized = (answer or "").strip().lower()
        if normalized in _APPROVE_WORDS:
            return ApprovalOutcome(True, ONCE)
        if self.allow_session_approval and normalized in _SESSION_WORDS:
            return ApprovalOutcome(True, SESSION)
        return ApprovalOutcome(False, REJECTED, "User rejected the operation.")

    def _render(self, request: ApprovalRequest) -> None:
        stage = request.stage or request.tool_name or "operation"
        target = request.target or _target_from_arguments(request.arguments)
        operation = request.operation or stage
        print(f"\nStage: {stage}")
        print(f"    Tool: {request.tool_name or operation}")
        if request.description:
            print(f"    Description: {request.description}")
        print(f"    Action: {operation}")
        if target:
            print(f"    Target: {target}")
        if request.risk:
            print(f"    Risk: {request.risk}")
        if request.decision:
            print(f"    Permission decision: {request.decision}")

        arguments = request.arguments or {}
        command = arguments.get("command")
        if command:
            print(f"    Command: {_preview_value(command)}")
        if arguments:
            print("    Arguments:")
            for key, value in arguments.items():
                print(f"      {key}: {_preview_value(value)}")
        if request.reason:
            print(f"    Reason approval needed: {request.reason}")

        if request.diff:
            print(f"\n    Proposed changes (diff):\n{_indent(request.diff)}")
        elif request.preview:
            print("\n    Proposed changes:")
            self._print_deletion_preview(request.preview)
        else:
            proposed = arguments.get("content") or arguments.get("new_content")
            if proposed:
                print(f"\n    Proposed content:\n{_indent(str(proposed))}")

    def _print_deletion_preview(self, preview: dict[str, Any]) -> None:
        print("      Deletion preview:")
        print(f"        Type: {'folder' if preview.get('is_directory') else 'file'}")
        print(
            f"        Contents: {preview.get('file_count', 0)} file(s), "
            f"{preview.get('directory_count', 0)} folder(s), "
            f"{_format_bytes(int(preview.get('total_bytes', 0)))}"
        )
        if preview.get("is_directory"):
            for entry in preview.get("entries", [])[:10]:
                print(f"          - {entry}")
            if preview.get("truncated"):
                print("          - ... (more files not shown)")
        print(
            "      A backup will be kept next to the target as "
            "'<name>.coding-agent.bak'."
        )

    def _confirm_deletion(
        self,
        request: ApprovalRequest,
        ask: Callable[[str], str],
    ) -> bool:
        preview = request.preview or {}
        try:
            if request.stage == "delete_project" or preview.get("is_project_root"):
                project_name = Path(request.project_dir or Path.cwd()).resolve().name
                answer = ask(
                    f"\nType DELETE and the project name '{project_name}' to delete "
                    "the ENTIRE project folder: "
                ).strip()
                return answer == f"DELETE {project_name}"
            if request.stage == "delete_folder" or preview.get("is_directory"):
                answer = ask(
                    "\nType DELETE to permanently delete this folder and all its "
                    "contents: "
                ).strip()
                return answer == "DELETE"
        except EOFError:
            return False
        return _yes_no(ask, "\nApprove this delete file stage? (yes/no): ")


def _yes_no(ask: Callable[[str], str], prompt: str) -> bool:
    try:
        answer = ask(prompt).strip().lower()
    except EOFError:
        return False
    return answer in _APPROVE_WORDS


def _target_from_arguments(arguments: dict[str, Any]) -> str:
    for key in ("path", "working_directory", "command", "query"):
        value = arguments.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _preview_value(value: Any, limit: int = 400) -> str:
    """Render one tool argument for the approval prompt without flooding it."""
    if isinstance(value, str):
        text = value.replace("\n", "\\n")
        return text if len(text) <= limit else text[: limit - 3] + "..."
    rendered = repr(value)
    return rendered if len(rendered) <= limit else rendered[: limit - 3] + "..."


def _indent(text: str, prefix: str = "      ") -> str:
    return "\n".join(prefix + line for line in str(text).splitlines())


def _format_bytes(total: int) -> str:
    """Render a byte count as a short human-readable size."""
    size = float(total)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"
