"""Validated, permission-gated tool execution for the dynamic agent loop."""

from __future__ import annotations

import difflib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import TOOL_TIMEOUT_SECONDS
from ..events import emit_event
from ..permissions import ALLOW, ASK, DENY, PermissionPolicy
from ..tools import edit_ops
from ..tools.registry import ToolRegistry, ToolSpec, validate_tool_arguments
from .session import AgentSession

_DELETE_TOOLS = {"delete_file", "delete_path", "delete_directory"}
_WRITE_TOOLS = {"create_file", "replace_text", "replace_lines", "insert_lines"}


@dataclass
class ToolCall:
    """One tool call proposed by the LLM."""

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    raw_arguments: str = ""
    parse_error: str | None = None


def parse_tool_arguments(raw: Any) -> tuple[dict[str, Any], str | None]:
    """Parse and normalize the JSON arguments of one proposed tool call."""
    if isinstance(raw, dict):
        return raw, None
    if raw is None or raw == "":
        return {}, None
    if not isinstance(raw, str):
        return {}, "Tool arguments must be a JSON object string."
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {}, f"Malformed JSON arguments: {exc.msg}"
    if not isinstance(value, dict):
        return {}, "Tool arguments must decode to a JSON object."
    return value, None


def parse_tool_call(raw_call: dict[str, Any], index: int = 0) -> ToolCall:
    """Convert a normalized LLM tool-call dict into a :class:`ToolCall`."""
    call_id = str(raw_call.get("id") or f"call_{index}")
    name = str(raw_call.get("name") or "")
    raw_arguments = raw_call.get("arguments", "{}")
    arguments, parse_error = parse_tool_arguments(raw_arguments)
    if raw_arguments is None or raw_arguments == "":
        normalized_raw = "{}"
    elif isinstance(raw_arguments, str):
        normalized_raw = raw_arguments
    else:
        normalized_raw = json.dumps(raw_arguments, default=str)
    return ToolCall(
        id=call_id,
        name=name,
        arguments=arguments,
        raw_arguments=normalized_raw,
        parse_error=parse_error,
    )


def normalize_tool_result(
    name: str,
    raw: Any,
    *,
    duration_ms: int | None = None,
) -> dict[str, Any]:
    """Wrap a raw tool return value in a consistent result envelope."""
    if not isinstance(raw, dict):
        return {
            "success": True,
            "tool": name,
            "result": raw,
            "error": None,
            "duration_ms": duration_ms,
            "truncated": False,
        }

    raw_error = raw.get("error")
    if "success" in raw:
        success = bool(raw.get("success"))
    else:
        success = raw_error is None
    error = None
    if raw_error:
        error = raw_error if isinstance(raw_error, str) else str(raw_error)
    return {
        "success": success,
        "tool": name,
        "result": raw,
        "error": error,
        "duration_ms": duration_ms,
        "truncated": False,
    }


def _error_envelope(
    name: str,
    error: str,
    *,
    duration_ms: int | None = None,
    **extra: Any,
) -> dict[str, Any]:
    envelope: dict[str, Any] = {
        "success": False,
        "tool": name,
        "result": None,
        "error": error,
        "duration_ms": duration_ms,
        "truncated": False,
    }
    envelope.update(extra)
    return envelope


def _truncate_envelope(envelope: dict[str, Any], max_chars: int) -> dict[str, Any]:
    """Limit the serialized size of a tool result while keeping valid JSON."""
    if max_chars <= 0:
        return envelope
    serialized = json.dumps(envelope, default=str)
    if len(serialized) <= max_chars:
        return envelope
    preview_budget = max(200, max_chars - 300)
    return {
        **envelope,
        "result": {
            "preview": serialized[:preview_budget],
            "truncated": True,
        },
        "truncated": True,
    }


def _effective_arguments(
    spec: ToolSpec, arguments: dict[str, Any], project_dir: str
) -> dict[str, Any]:
    """Add safe defaults the runtime owns (e.g. command working directory)."""
    effective = dict(arguments)
    if spec.name in {"run_command", "run_tests"}:
        if not effective.get("working_directory"):
            effective["working_directory"] = project_dir
    return effective


def _path_boundary_error(
    arguments: dict[str, Any], project_dir: str
) -> str | None:
    """Reject path arguments that resolve outside the approved project."""
    try:
        root = Path(project_dir).resolve()
    except OSError as exc:
        return f"Cannot resolve the project directory: {exc}"

    for key in ("path", "working_directory", "base"):
        raw = arguments.get(key)
        if not isinstance(raw, str) or not raw.strip():
            continue
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            resolved = candidate.resolve()
        except OSError as exc:
            return f"Cannot resolve {key} '{raw}': {exc}"
        try:
            resolved.relative_to(root)
        except ValueError:
            return (
                f"Access denied: {key} '{raw}' resolves to {resolved}, which is "
                "outside the approved project directory."
            )
    return None


def _dispatch_with_timeout(
    registry: ToolRegistry,
    spec: ToolSpec,
    arguments: dict[str, Any],
    project_dir: str,
    timeout: int,
) -> dict[str, Any]:
    """Run one tool, applying a timeout to read-only calls.

    Side-effecting tools are never abandoned mid-write: their handlers (and
    command tools) enforce their own timeouts. Read-only work can safely run in
    a worker thread that is abandoned on timeout.
    """
    if not spec.read_only or timeout <= 0:
        return registry.dispatch(spec.name, arguments, base=project_dir)

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(registry.dispatch, spec.name, arguments, base=project_dir)
    try:
        return future.result(timeout=timeout)
    except TimeoutError:
        return {
            "success": False,
            "error": f"Tool '{spec.name}' timed out after {timeout} seconds.",
        }
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _approval_context(
    spec: ToolSpec, arguments: dict[str, Any], project_dir: str
) -> tuple[dict[str, Any] | None, str]:
    """Build optional deletion preview and diff text for an approval prompt."""
    if spec.name in _DELETE_TOOLS or spec.risk == "destructive":
        path = str(arguments.get("path", "")).strip()
        if path:
            preview = edit_ops.preview_delete(path, base=project_dir)
            if not preview.get("success"):
                return {
                    "_error": preview.get("error", "Deletion preview unavailable.")
                }, ""
            return preview, ""
        return None, ""

    try:
        if spec.name == "replace_text":
            path = str(arguments.get("path", "")).strip()
            old_text = str(arguments.get("old_text", ""))
            new_text = str(arguments.get("new_text", ""))
            target = Path(path)
            if not target.is_absolute():
                target = Path(project_dir) / target
            if target.is_file():
                original = target.read_text(encoding="utf-8")
                proposed = original.replace(old_text, new_text)
                result = edit_ops.get_file_diff(path, proposed, base=project_dir)
                return None, str(result.get("diff") or "")

        if spec.name == "create_file":
            path = str(arguments.get("path", "")).strip()
            content = str(arguments.get("content", ""))
            if path:
                target = Path(path)
                if not target.is_absolute():
                    target = Path(project_dir) / target
                original = (
                    target.read_text(encoding="utf-8") if target.is_file() else ""
                )
                diff = difflib.unified_diff(
                    original.splitlines(keepends=True),
                    content.splitlines(keepends=True),
                    fromfile=f"a/{path}",
                    tofile=f"b/{path}",
                    lineterm="",
                )
                return None, "".join(diff)
    except Exception:  # noqa: BLE001 - preview is best-effort
        return None, ""
    return None, ""


def _record_side_effect(
    session: AgentSession,
    call: ToolCall,
    raw: Any,
) -> None:
    """Track files modified or deleted by successful tool calls."""
    if not isinstance(raw, dict) or not raw.get("success"):
        return
    path = str(call.arguments.get("path", "")).strip()
    if not path:
        return
    if call.name in _WRITE_TOOLS and not raw.get("already_present"):
        if path not in session.modified_files:
            session.modified_files.append(path)
    elif call.name in _DELETE_TOOLS:
        if path not in session.deleted_paths:
            session.deleted_paths.append(path)


def execute_tool_call(
    call: ToolCall,
    *,
    registry: ToolRegistry,
    policy: PermissionPolicy,
    project_dir: str,
    session: AgentSession,
    timeout: int = TOOL_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Validate, authorize, execute, and normalize one tool call."""
    emit_event(
        "tool_call",
        tool=call.name,
        argument_keys=sorted(call.arguments.keys()),
        step=session.step,
    )

    if call.parse_error:
        emit_event("tool_call_invalid", tool=call.name, reason=call.parse_error)
        return _error_envelope(call.name, call.parse_error)

    spec = registry.get(call.name)
    if spec is None:
        error = f"Unknown tool: {call.name}"
        emit_event("tool_call_invalid", tool=call.name, reason=error)
        return _error_envelope(call.name, error)

    effective_arguments = _effective_arguments(spec, call.arguments, project_dir)
    errors = validate_tool_arguments(spec, effective_arguments)
    if errors:
        error = f"Invalid arguments for {call.name}: " + "; ".join(errors)
        emit_event(
            "tool_call_invalid",
            tool=call.name,
            errors=errors,
            step=session.step,
        )
        return _error_envelope(call.name, error, invalid_arguments=errors)

    boundary_error = _path_boundary_error(effective_arguments, project_dir)
    if boundary_error:
        emit_event(
            "permission_decision",
            tool=call.name,
            risk=spec.risk,
            decision=DENY,
            mode=policy.mode,
            reason=boundary_error,
            step=session.step,
        )
        session.denials.append(f"{call.name}: outside project boundary")
        return _error_envelope(
            call.name,
            boundary_error,
            denied=True,
            permission="deny",
        )

    decision = policy.classify(spec.name, spec.risk, effective_arguments)
    emit_event(
        "permission_decision",
        tool=call.name,
        risk=spec.risk,
        decision=decision,
        mode=policy.mode,
        step=session.step,
    )

    if decision == DENY:
        if call.name == "run_command":
            reason = "Command is prohibited by the security policy."
        else:
            reason = (
                f"Tool '{call.name}' ({spec.risk}) is denied by permission "
                f"mode '{policy.mode}'."
            )
        session.denials.append(f"{call.name}: denied")
        emit_event("tool_result", tool=call.name, success=False, denied=True)
        return _error_envelope(
            call.name,
            reason,
            denied=True,
            permission="deny",
        )

    if decision == ASK:
        preview, diff = _approval_context(spec, effective_arguments, project_dir)
        if preview and preview.get("_error"):
            error = str(preview.get("_error"))
            session.denials.append(f"{call.name}: {error}")
            return _error_envelope(call.name, error, denied=True, permission="ask")
        if spec.approval_stage in {
            "delete_file",
            "delete_folder",
            "delete_project",
        } or (preview and preview.get("is_project_root")):
            stage = spec.approval_stage or "delete_file"
            if preview and preview.get("is_project_root"):
                stage = "delete_project"
        else:
            stage = spec.approval_stage or spec.name
        path_label = str(
            effective_arguments.get("path")
            or effective_arguments.get("working_directory")
            or project_dir
        )
        approved = policy.confirm_stage(
            stage=stage,
            operation=call.name,
            path=path_label,
            reason=(
                f"Tool '{call.name}' has risk '{spec.risk}' and requires "
                f"approval under permission mode '{policy.mode}'."
            ),
            preview=preview if preview and not preview.get("_error") else None,
            project_dir=project_dir,
            description=spec.description,
            arguments=effective_arguments,
            diff=diff,
        )
        emit_event(
            "approval_result",
            tool=call.name,
            stage=stage,
            approved=approved,
            step=session.step,
        )
        if not approved:
            session.denials.append(f"{call.name}: rejected by user")
            return _error_envelope(
                call.name,
                f"User rejected tool call: {call.name}",
                denied=True,
                permission="ask",
                approved=False,
            )

    started = time.perf_counter()
    try:
        raw = _dispatch_with_timeout(
            registry, spec, effective_arguments, project_dir, timeout
        )
    except Exception as exc:  # noqa: BLE001 - tool failures never crash the loop
        duration_ms = int((time.perf_counter() - started) * 1000)
        error = f"Tool '{call.name}' failed: {exc}"
        emit_event(
            "tool_result",
            tool=call.name,
            success=False,
            error=error[:500],
            duration_ms=duration_ms,
            step=session.step,
        )
        return _error_envelope(call.name, error, duration_ms=duration_ms)

    duration_ms = int((time.perf_counter() - started) * 1000)
    emit_event(
        "tool_execution",
        tool=call.name,
        duration_ms=duration_ms,
        step=session.step,
    )
    envelope = normalize_tool_result(call.name, raw, duration_ms=duration_ms)
    emit_event(
        "tool_result",
        tool=call.name,
        success=envelope["success"],
        error=(envelope.get("error") or "")[:500] or None,
        duration_ms=duration_ms,
        step=session.step,
    )
    if envelope["success"]:
        _record_side_effect(session, call, raw)
    return _truncate_envelope(envelope, session.max_output_chars)


def _parallelizable(
    calls: list[ToolCall],
    registry: ToolRegistry,
    policy: PermissionPolicy,
) -> bool:
    """Only independent, read-only, auto-allowed calls may run in parallel."""
    if len(calls) < 2:
        return False
    for call in calls:
        if call.parse_error:
            return False
        spec = registry.get(call.name)
        if spec is None or not spec.read_only:
            return False
        if validate_tool_arguments(spec, call.arguments):
            return False
        if policy.classify(spec.name, spec.risk, call.arguments) != ALLOW:
            return False
    return True


def execute_tool_calls(
    calls: list[ToolCall],
    *,
    registry: ToolRegistry,
    policy: PermissionPolicy,
    project_dir: str,
    session: AgentSession,
    timeout: int = TOOL_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    """Execute a batch of calls, parallelizing only safe read-only calls."""
    if not calls:
        return []
    if not _parallelizable(calls, registry, policy):
        return [
            execute_tool_call(
                call,
                registry=registry,
                policy=policy,
                project_dir=project_dir,
                session=session,
                timeout=timeout,
            )
            for call in calls
        ]

    max_workers = min(4, len(calls))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [
            executor.submit(
                execute_tool_call,
                call,
                registry=registry,
                policy=policy,
                project_dir=project_dir,
                session=session,
                timeout=timeout,
            )
            for call in calls
        ]
        results: list[dict[str, Any]] = []
        for call, future in zip(calls, futures):
            try:
                results.append(future.result())
            except Exception as exc:  # noqa: BLE001
                results.append(
                    _error_envelope(call.name, f"Tool execution failed: {exc}")
                )
        return results
