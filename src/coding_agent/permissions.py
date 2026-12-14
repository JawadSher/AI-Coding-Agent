"""Permission policy for tool execution.

Inspired by OpenCode/VS Code agent modes: every side-effecting action is
classified (allow / ask / deny) by a single policy object instead of ad-hoc
``input()`` calls scattered through the graph.

Modes:
- ``ask``      — prompt the user for every side-effecting stage (default).
- ``auto``     — allow edits/creates/commands; still ask for deletions and
                 deny dangerous commands.
- ``readonly`` — deny every side effect; read-only tools always allowed.

Deletions always require explicit confirmation (typed ``DELETE`` for folders,
``DELETE <project-name>`` for the project root) regardless of mode, and
dangerous shell commands are denied in every mode.
"""

from __future__ import annotations

import builtins
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .config import PERMISSION_MODE

ALLOW = "allow"
ASK = "ask"
DENY = "deny"

MODES = {"ask", "auto", "readonly"}

# Shell fragments that are never executed, in any mode.
DANGEROUS_COMMAND_PATTERNS: tuple[str, ...] = (
    r"\brm\s+-[a-z]*r[a-z]*f\b",
    r"\brm\s+-[a-z]*f[a-z]*r\b",
    r"\brmdir\b",
    r"\bdel\s+/[sq]\b",
    r"\brd\s+/[sq]\b",
    r"\bRemove-Item\b.*\s-Recurse\b",
    r"\bformat\s+[a-z]:",
    r"\bmkfs\b",
    r"\bdd\s+if=",
    r">\s*/dev/(sd|hd|nvme)",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bhalt\b",
    r"\bpoweroff\b",
    r"\bchmod\s+-R\s+777\b",
    r"\bchown\s+-R\b",
    r"\bcurl\b[^|]*\|\s*(sh|bash|zsh|powershell|pwsh)\b",
    r"\bwget\b[^|]*\|\s*(sh|bash|zsh)\b",
    r"\bInvoke-Expression\b",
    r"\biex\b",
    r":\(\)\s*\{",
    r"\bkill\s+-9\s+-1\b",
    r"\bpkill\s+-9\b",
    r"\bkillall\s+-9\b",
    r"\bnet\s+user\b.*\s/add\b",
    r"\breg\s+(add|delete)\b",
    r"\bSet-MpPreference\b.*-DisableRealtimeMonitoring",
)

_COMPILED_DANGEROUS = tuple(
    re.compile(p, re.IGNORECASE) for p in DANGEROUS_COMMAND_PATTERNS
)


def is_dangerous_command(command: str) -> bool:
    """Return True when a shell command matches the denylist."""
    return any(pattern.search(command or "") for pattern in _COMPILED_DANGEROUS)


@dataclass
class PermissionPolicy:
    """Decide allow/ask/deny for a tool invocation."""

    mode: str = PERMISSION_MODE
    session_allowlist: set[str] = field(default_factory=set)
    input_fn: Callable[[str], str] | None = None

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            self.mode = "ask"
        if self.input_fn is None:
            # Resolve dynamically so tests can patch builtins.input.
            self.input_fn = builtins.input

    # -- classification -----------------------------------------------------

    def classify(self, tool_name: str, risk: str, arguments: dict[str, Any]) -> str:
        """Return ALLOW, ASK, or DENY for a proposed tool call."""
        if tool_name == "run_command" and is_dangerous_command(
            str(arguments.get("command", ""))
        ):
            return DENY
        if risk == "read":
            return ALLOW
        if self.mode == "readonly":
            return DENY
        if tool_name in self.session_allowlist:
            return ALLOW
        if risk == "destructive":
            return ASK
        if self.mode == "auto":
            return ALLOW
        return ASK

    # -- interactive confirmation ------------------------------------------

    def _ask_yes_no(self, prompt: str) -> bool:
        try:
            answer = self.input_fn(prompt).strip().lower()
        except EOFError:
            return False
        return answer in {"y", "yes"}

    def confirm_stage(
        self,
        *,
        stage: str,
        operation: str,
        path: str,
        reason: str,
        preview: dict[str, Any] | None = None,
        project_dir: str | Path | None = None,
        description: str = "",
        arguments: dict[str, Any] | None = None,
        diff: str = "",
    ) -> bool:
        """Ask the user to approve one side-effecting stage.

        Deletions use strength-scaled typed confirmation; everything else
        uses yes/no. Returns True only on explicit approval. ``arguments``,
        ``description``, and ``diff`` are optional extras used by the dynamic
        tool runtime so the user can see exactly what a tool call will do.
        """
        print(f"\nStage: {stage}")
        print(f"    Action: {operation}")
        print(f"    Path: {path}")
        if description:
            print(f"    Tool: {description}")
        if arguments:
            print("    Arguments:")
            for key, value in arguments.items():
                print(f"      {key}: {_preview_value(value)}")
        if reason:
            print(f"    LLM reason: {reason}")
        if diff:
            print(f"\nProposed diff:\n{diff}")

        if preview is not None:
            self._print_deletion_preview(preview)

        if stage in {"delete_file", "delete_folder", "delete_project"}:
            return self._confirm_deletion(stage, preview, project_dir)
        return self._ask_yes_no(
            f"\nApprove this {stage.replace('_', ' ')} stage? (yes/no): "
        )

    def _print_deletion_preview(self, preview: dict[str, Any]) -> None:
        print("    Deletion preview:")
        print(f"      Type: {'folder' if preview.get('is_directory') else 'file'}")
        print(
            f"      Contents: {preview.get('file_count', 0)} file(s), "
            f"{preview.get('directory_count', 0)} folder(s), "
            f"{_format_bytes(int(preview.get('total_bytes', 0)))}"
        )
        if preview.get("is_directory"):
            for entry in preview.get("entries", [])[:10]:
                print(f"        - {entry}")
            if preview.get("truncated"):
                print("        - ... (more files not shown)")
        print(
            "    A backup will be kept next to the target as "
            "'<name>.coding-agent.bak'."
        )

    def _confirm_deletion(
        self,
        stage: str,
        preview: dict[str, Any] | None,
        project_dir: str | Path | None,
    ) -> bool:
        try:
            if stage == "delete_project":
                project_name = Path(project_dir or Path.cwd()).resolve().name
                answer = self.input_fn(
                    f"\nType DELETE and the project name '{project_name}' to delete "
                    "the ENTIRE project folder: "
                ).strip()
                return answer == f"DELETE {project_name}"
            if stage == "delete_folder" or (preview and preview.get("is_directory")):
                answer = self.input_fn(
                    "\nType DELETE to permanently delete this folder and all its contents: "
                ).strip()
                return answer == "DELETE"
        except EOFError:
            return False
        return self._ask_yes_no("\nApprove this delete file stage? (yes/no): ")

    def confirm_command(self, command: str, working_directory: str | None) -> bool:
        """Ask before running a shell command (used by the agent loop)."""
        print(f"\nCommand requested:\n    {command}")
        if working_directory:
            print(f"    Working directory: {working_directory}")
        return self._ask_yes_no("\nApprove this command? (yes/no): ")


def _preview_value(value: Any, limit: int = 400) -> str:
    """Render one tool argument for the approval prompt without flooding it."""
    if isinstance(value, str):
        text = value.replace("\n", "\\n")
        return text if len(text) <= limit else text[: limit - 3] + "..."
    rendered = repr(value)
    return rendered if len(rendered) <= limit else rendered[: limit - 3] + "..."


def _format_bytes(total: int) -> str:
    """Render a byte count as a short human-readable size."""
    size = float(total)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"
