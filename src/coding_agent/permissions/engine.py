"""Central permission engine.

The model proposes a tool call; this engine independently classifies it as
``allow``, ``ask``, or ``deny`` using the registered tool's permission category,
the configured rules, path/command checks, and the active mode. Any risk or
approval hint supplied by the model is ignored by design.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Mapping

from ..config import PERMISSION_MODE
from ..modes import mode_allows_tool, normalize_mode
from .approval import (
    ONCE,
    REJECTED,
    SESSION,
    ApprovalManager,
    ApprovalOutcome,
    ApprovalRequest,
)
from .rules import (
    ALLOW,
    ASK,
    DECISIONS,
    DENY,
    MODES,
    PermissionRules,
    PermissionRuleStore,
    command_path_tokens,
    command_protected_path,
    command_references_secret_path,
    is_protected_path,
    is_protected_project_path,
    rule_store_from_mapping,
)

_PATH_ARGUMENT_KEYS = ("path", "working_directory", "base")
_PERMISSION_CATEGORIES = {"read", "write", "execute", "destructive"}


@dataclass(frozen=True)
class PermissionRequest:
    """One proposed tool invocation to evaluate."""

    tool_name: str
    permission: str = "read"
    arguments: dict[str, Any] = field(default_factory=dict)
    project_dir: str | Path | None = None
    operation: str = ""
    approval_stage: str | None = None
    description: str = ""
    risk: str | None = None  # legacy alias for permission; never model-supplied


@dataclass(frozen=True)
class PermissionDecision:
    """Structured result from the permission engine."""

    decision: str
    reason: str = ""
    rule: str = ""
    tool: str = ""
    risk: str = ""
    target: str = ""

    @property
    def allowed(self) -> bool:
        return self.decision == ALLOW

    @property
    def requires_approval(self) -> bool:
        return self.decision == ASK

    @property
    def denied(self) -> bool:
        return self.decision == DENY

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "rule": self.rule,
            "tool": self.tool,
            "risk": self.risk,
            "target": self.target,
        }


def _target_for(arguments: dict[str, Any], project_dir: str | Path | None) -> str:
    for key in ("path", "working_directory", "command", "query"):
        value = arguments.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return str(project_dir) if project_dir else ""


class PermissionEngine:
    """Classify tool requests against configurable rules."""

    def __init__(
        self,
        rules: PermissionRules | None = None,
        *,
        mode: str = "ask",
        session_allowlist: set[str] | None = None,
        saved_rules: PermissionRuleStore | Mapping[str, str] | None = None,
        agent_mode: str = "build",
    ) -> None:
        self.rules = replace(rules) if rules is not None else PermissionRules()
        if isinstance(saved_rules, PermissionRuleStore):
            self.rule_store = saved_rules
        elif saved_rules:
            self.rule_store = rule_store_from_mapping(saved_rules)
        else:
            self.rule_store = PermissionRuleStore()
        self.mode = mode
        self.agent_mode = agent_mode
        self.session_allowlist = set(session_allowlist or set())

    # -- public API ---------------------------------------------------------

    def evaluate(self, request: PermissionRequest) -> PermissionDecision:
        """Return ALLOW, ASK, or DENY with a human-readable, structured reason."""
        tool_name = str(request.tool_name or "")
        arguments = request.arguments if isinstance(request.arguments, dict) else {}
        permission = (request.permission or request.risk or "ask").strip().lower()
        if permission not in _PERMISSION_CATEGORIES:
            permission = "ask"
        project_dir = request.project_dir
        target = _target_for(arguments, project_dir)

        def result(
            decision: str,
            rule: str,
            reason: str,
            *,
            target_override: str | None = None,
        ) -> PermissionDecision:
            return PermissionDecision(
                decision=decision,
                reason=reason,
                rule=rule,
                tool=tool_name,
                risk=permission,
                target=target_override if target_override is not None else target,
            )

        # 1. Hard security rules always run first. They cannot be bypassed by
        # mode, session allowlists, saved rules, or model-supplied risk hints.
        path_decision = self._check_paths(arguments, project_dir, result)
        if path_decision is not None:
            return path_decision

        command_decision = self._check_command(arguments, project_dir, result)
        if command_decision is not None:
            return command_decision

        # 1b. Agent-mode capabilities. Read-only modes cannot be bypassed by
        # permission overrides, session allowlists, or saved rules.
        command = str(arguments.get("command", "") or "")
        mode_allowed, mode_reason = mode_allows_tool(
            self.agent_mode,
            tool_name,
            permission=permission,
            arguments=arguments,
            command_is_safe=bool(command) and self.rules.safe_validation(command),
        )
        if not mode_allowed:
            return result(DENY, "agent_mode", mode_reason)

        # Secret-file policy "ask" is deferred until after mode/override
        # handling below.
        secret_ask = self._secret_requires_approval(arguments, project_dir)

        # 2. Read-only mode denies every non-read side effect, including
        # destructive operations and validation commands.
        if self.mode_is_readonly and permission != "read":
            return result(
                DENY,
                "readonly_mode",
                f"Tool '{tool_name}' ({permission}) is denied by permission "
                "mode 'readonly'.",
            )

        # 3. Explicit configurable overrides and saved rules. Destructive
        # operations, installs, and potentially destructive commands still
        # require approval regardless of an allow override.
        override = self._override_for(tool_name, permission)
        if override == DENY:
            return result(
                DENY,
                "rule_override",
                f"Tool '{tool_name}' is denied by a configured permission rule.",
            )
        if secret_ask:
            return result(
                ASK,
                "secret_file",
                "Access to a secret file requires explicit approval under the "
                "configured secret-file policy.",
            )

        if permission == "destructive":
            return result(
                ASK,
                "destructive_operation",
                f"Tool '{tool_name}' is destructive and requires explicit approval.",
            )

        command = str(arguments.get("command", "") or "")
        if command:
            if self.rules.dependency_install(command):
                return result(
                    ASK,
                    "dependency_install",
                    "Installing or updating dependencies requires explicit approval.",
                )
            if self.rules.potentially_destructive(command):
                return result(
                    ASK,
                    "potentially_destructive_command",
                    "This command may be destructive and requires explicit approval.",
                )

        if override == ASK:
            return result(
                ASK,
                "rule_override",
                f"Tool '{tool_name}' requires approval under a configured rule.",
            )

        if permission == "read":
            return result(ALLOW, "read_only", "Read-only access is allowed.")

        if override == ALLOW:
            return result(
                ALLOW,
                "rule_override",
                f"Tool '{tool_name}' is allowed by a configured permission rule.",
            )

        if tool_name in self.session_allowlist or "*" in self.session_allowlist:
            return result(
                ALLOW,
                "session_approval",
                f"Tool '{tool_name}' was approved for this session.",
            )

        if tool_name == "run_tests" or self.rules.safe_validation(command):
            return result(
                ALLOW,
                "safe_validation",
                "Approved safe validation command is allowed.",
            )

        if self.mode == "auto":
            return result(
                ALLOW,
                "auto_mode",
                f"Tool '{tool_name}' is allowed by permission mode 'auto'.",
            )

        return result(
            ASK,
            "ask_mode",
            f"Tool '{tool_name}' ({permission}) requires explicit approval under "
            f"permission mode '{self.mode}'.",
        )

    def classify(
        self,
        tool_name: str,
        risk: str,
        arguments: dict[str, Any] | None = None,
        *,
        project_dir: str | Path | None = None,
    ) -> str:
        return self.evaluate(
            PermissionRequest(
                tool_name=tool_name,
                permission=risk,
                arguments=arguments or {},
                project_dir=project_dir,
            )
        ).decision

    # -- internals ----------------------------------------------------------

    @property
    def mode(self) -> str:
        return getattr(self, "_mode", "ask")

    @mode.setter
    def mode(self, value: str) -> None:
        self._mode = value if value in MODES else "ask"

    @property
    def mode_is_readonly(self) -> bool:
        return self.mode == "readonly"

    @property
    def agent_mode(self) -> str:
        return getattr(self, "_agent_mode", "build")

    @agent_mode.setter
    def agent_mode(self, value: str) -> None:
        self._agent_mode = normalize_mode(value)

    @property
    def session_allowlist(self) -> set[str]:
        return getattr(self, "_session_allowlist", set())

    @session_allowlist.setter
    def session_allowlist(self, value: set[str]) -> None:
        self._session_allowlist = set(value or set())

    def _override_for(self, tool_name: str, permission: str) -> str | None:
        for key in (tool_name, permission, "*"):
            saved = self.rule_store.get(key)
            if saved in DECISIONS:
                return saved
        for key in (tool_name, permission, "*"):
            value = self.rules.tool_overrides.get(key)
            if value in DECISIONS:
                return value
        return None

    def _secret_requires_approval(
        self,
        arguments: dict[str, Any],
        project_dir: str | Path | None = None,
    ) -> bool:
        if self.rules.secret_file_policy != ASK:
            return False
        root: Path | None = None
        if project_dir is not None:
            try:
                root = Path(project_dir).resolve()
            except OSError:
                root = None
        for key in _PATH_ARGUMENT_KEYS:
            value = arguments.get(key)
            if not isinstance(value, str) or not value.strip():
                continue
            text = value.strip()
            if self.rules.secret_path(text):
                return True
            if root is not None:
                candidate = Path(text)
                if not candidate.is_absolute():
                    candidate = root / candidate
                try:
                    if self.rules.secret_path(candidate.resolve()):
                        return True
                except OSError:
                    pass
        command = str(arguments.get("command", "") or "")
        if command:
            token = command_references_secret_path(
                command, allowlist=self.rules.secret_allowlist
            )
            if token:
                return True
        return False

    def _path_denial(
        self,
        text: str,
        project_dir: str | Path | None,
        result: Callable[..., PermissionDecision],
    ) -> PermissionDecision | None:
        """Return a denial for protected/secret paths (raw or resolved)."""
        candidates = [text]
        if project_dir is not None:
            try:
                root = Path(project_dir).resolve()
                candidate = Path(text)
                if not candidate.is_absolute():
                    candidate = root / candidate
                resolved = str(candidate.resolve())
                if resolved not in candidates:
                    candidates.append(resolved)
            except OSError:
                pass

        for candidate_text in candidates:
            if is_protected_path(candidate_text, self.rules.protected_directories):
                return result(
                    DENY,
                    "protected_path",
                    f"Access denied: '{text}' is inside a protected system "
                    "directory.",
                    target_override=text,
                )
            if is_protected_project_path(candidate_text):
                return result(
                    DENY,
                    "protected_path",
                    f"Access denied: '{text}' is inside a protected project " "path.",
                    target_override=text,
                )
            if self.rules.secret_path(candidate_text) and (
                self.rules.secret_file_policy == DENY
            ):
                return result(
                    DENY,
                    "secret_file",
                    f"Access denied: '{text}' is a secret file. Access requires "
                    "an explicit separate secret-file policy.",
                    target_override=text,
                )
        return None

    def _check_paths(
        self,
        arguments: dict[str, Any],
        project_dir: str | Path | None,
        result: Callable[..., PermissionDecision],
    ) -> PermissionDecision | None:
        root: Path | None = None
        if project_dir is not None:
            try:
                root = Path(project_dir).resolve()
            except OSError as exc:
                return result(
                    DENY,
                    "project_boundary",
                    f"Cannot resolve the project directory: {exc}",
                )

        for key in _PATH_ARGUMENT_KEYS:
            raw = arguments.get(key)
            if not isinstance(raw, str) or not raw.strip():
                continue
            text = raw.strip()
            # Check the literal path first so protected/secret denials are
            # reported directly instead of as generic boundary failures.
            raw_denial = self._path_denial(text, None, result)
            if raw_denial is not None:
                return raw_denial

            if root is None:
                continue
            candidate = Path(text)
            if not candidate.is_absolute():
                candidate = root / candidate
            try:
                resolved = candidate.resolve()
            except OSError as exc:
                return result(
                    DENY,
                    "project_boundary",
                    f"Cannot resolve {key} '{text}': {exc}",
                    target_override=text,
                )
            try:
                resolved.relative_to(root)
            except ValueError:
                return result(
                    DENY,
                    "project_boundary",
                    f"Access denied: {key} '{text}' resolves to {resolved}, which "
                    "is outside the approved project directory (outside project "
                    "boundary).",
                    target_override=text,
                )
            # Re-check protected/secret rules against the resolved path so a
            # relative path or symlink cannot bypass them.
            resolved_denial = self._path_denial(text, project_dir, result)
            if resolved_denial is not None:
                return resolved_denial
        return None

    def _check_command(
        self,
        arguments: dict[str, Any],
        project_dir: str | Path | None,
        result: Callable[..., PermissionDecision],
    ) -> PermissionDecision | None:
        command = arguments.get("command")
        if not isinstance(command, str) or not command.strip():
            return None

        if self.rules.dangerous(command):
            return result(
                DENY,
                "dangerous_command",
                "Command is prohibited by the security policy.",
            )

        secret_token = command_references_secret_path(
            command, allowlist=self.rules.secret_allowlist
        )
        if secret_token and self.rules.secret_file_policy == DENY:
            return result(
                DENY,
                "secret_file",
                f"Access denied: command references secret file '{secret_token}'.",
                target_override=secret_token,
            )

        protected_token = command_protected_path(
            command, self.rules.protected_directories
        )
        if protected_token:
            return result(
                DENY,
                "protected_path",
                f"Access denied: command references protected path "
                f"'{protected_token}'.",
                target_override=protected_token,
            )

        if project_dir is None:
            return None
        try:
            root = Path(project_dir).resolve()
        except OSError as exc:
            return result(
                DENY,
                "project_boundary",
                f"Cannot resolve the project directory: {exc}",
            )
        for token in command_path_tokens(command):
            if is_protected_project_path(token):
                return result(
                    DENY,
                    "protected_path",
                    f"Access denied: command references protected project path "
                    f"'{token}'.",
                    target_override=token,
                )
            candidate = Path(token)
            if not candidate.is_absolute():
                candidate = root / candidate
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            try:
                resolved.relative_to(root)
            except ValueError:
                return result(
                    DENY,
                    "project_boundary",
                    f"Access denied: command path '{token}' resolves to "
                    f"{resolved}, which is outside the approved project directory "
                    "(outside project boundary).",
                    target_override=token,
                )
            if is_protected_path(resolved, self.rules.protected_directories):
                return result(
                    DENY,
                    "protected_path",
                    f"Access denied: command references protected path " f"'{token}'.",
                    target_override=token,
                )
        return None


@dataclass
class PermissionPolicy:
    """Backward-compatible facade combining engine, rules, and approvals.

    Existing callers pass ``mode``/``session_allowlist``/``input_fn`` and call
    ``classify()``, ``confirm_stage()``, or ``confirm_command()``. New callers
    should use :meth:`evaluate` for structured decisions and
    :meth:`confirm_approval` for approval outcomes.
    """

    mode: str = PERMISSION_MODE
    agent_mode: str = "build"
    session_allowlist: set[str] = field(default_factory=set)
    input_fn: Callable[[str], str] | None = None
    rules: PermissionRules | None = None
    allow_secret_files: bool | None = None
    secret_file_policy: str | None = None
    tool_overrides: dict[str, str] | None = None
    saved_rules_path: Path | str | None = None
    saved_rules: Mapping[str, str] | PermissionRuleStore | None = None
    engine: PermissionEngine = field(init=False, repr=False)
    approvals: ApprovalManager = field(init=False, repr=False)
    rule_store: PermissionRuleStore = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            self.mode = "ask"
        self.agent_mode = normalize_mode(self.agent_mode)
        self.session_allowlist = set(self.session_allowlist or set())

        rules = replace(self.rules) if self.rules is not None else PermissionRules()
        # Normalize the base rules first, then apply explicit policy overrides
        # so they cannot be reverted by the compatibility secret_policy alias.
        PermissionRules.__post_init__(rules)
        if self.allow_secret_files is not None:
            rules.secret_file_policy = ALLOW if self.allow_secret_files else DENY
        if self.secret_file_policy is not None:
            value = str(self.secret_file_policy).strip().lower()
            if value in DECISIONS:
                rules.secret_file_policy = value
        if self.tool_overrides:
            merged = dict(rules.tool_overrides)
            for key, value in self.tool_overrides.items():
                decision = str(value).strip().lower()
                if decision in DECISIONS:
                    merged[str(key)] = decision
            rules.tool_overrides = merged
        rules.secret_policy = rules.secret_file_policy

        if isinstance(self.saved_rules, PermissionRuleStore):
            store = self.saved_rules
        else:
            if self.saved_rules_path is not None:
                store = PermissionRuleStore(path=self.saved_rules_path)
            elif isinstance(self.saved_rules, Mapping):
                store = rule_store_from_mapping(self.saved_rules)
            else:
                store = PermissionRuleStore()
            if isinstance(self.saved_rules, Mapping):
                for key, value in self.saved_rules.items():
                    store.set(str(key), str(value), persist=False)

        self.rules = rules
        self.rule_store = store
        self.engine = PermissionEngine(rules, saved_rules=store)
        self.engine.mode = self.mode
        self.engine.agent_mode = self.agent_mode
        self.engine.session_allowlist = self.session_allowlist
        self.approvals = ApprovalManager()

    # -- engine facade ------------------------------------------------------

    def evaluate(
        self,
        tool_name: str,
        permission: str | None = None,
        arguments: dict[str, Any] | None = None,
        *,
        project_dir: str | Path | None = None,
        operation: str = "",
        approval_stage: str | None = None,
        description: str = "",
        risk: str | None = None,
    ) -> PermissionDecision:
        self.engine.mode = self.mode
        self.engine.agent_mode = self.agent_mode
        self.engine.session_allowlist = self.session_allowlist
        return self.engine.evaluate(
            PermissionRequest(
                tool_name=tool_name,
                permission=permission or risk or "ask",
                arguments=arguments or {},
                project_dir=project_dir,
                operation=operation,
                approval_stage=approval_stage,
                description=description,
            )
        )

    def classify(
        self,
        tool_name: str,
        risk: str,
        arguments: dict[str, Any] | None = None,
        *,
        project_dir: str | Path | None = None,
    ) -> str:
        return self.evaluate(
            tool_name,
            risk,
            arguments,
            project_dir=project_dir,
        ).decision

    # -- approval facade ----------------------------------------------------

    def confirm_approval(self, request: ApprovalRequest) -> ApprovalOutcome:
        """Prompt the user and apply session-level approval when chosen."""
        outcome = self.approvals.prompt(request, input_fn=self.input_fn)
        if outcome.approved and outcome.scope == SESSION and request.tool_name:
            self.grant_session(request.tool_name)
        return outcome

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
        tool_name: str | None = None,
        risk: str = "",
    ) -> bool:
        """Ask the user to approve one side-effecting stage (boolean legacy API)."""
        request = ApprovalRequest(
            stage=stage,
            tool_name=tool_name or operation.lower(),
            operation=operation,
            description=description,
            target=path,
            arguments=dict(arguments or {}),
            reason=reason,
            preview=preview,
            project_dir=project_dir,
            diff=diff,
            risk=risk,
            decision=ASK,
        )
        return self.confirm_approval(request).approved

    def confirm_command(self, command: str, working_directory: str | None) -> bool:
        """Ask before running a shell command (used by legacy callers)."""
        request = ApprovalRequest(
            stage="run_command",
            tool_name="run_command",
            operation="run_command",
            description="Run a shell command and capture its output.",
            target=working_directory or "",
            arguments={
                "command": command,
                **(
                    {"working_directory": working_directory}
                    if working_directory
                    else {}
                ),
            },
            reason="Running a shell command requires explicit approval.",
            decision=ASK,
            risk="execute",
        )
        return self.confirm_approval(request).approved

    # -- session / saved rules ---------------------------------------------

    def grant_session(self, tool_name: str) -> None:
        if tool_name:
            self.session_allowlist.add(tool_name)
            self.engine.session_allowlist = self.session_allowlist

    def revoke_session(self, tool_name: str) -> None:
        self.session_allowlist.discard(tool_name)
        self.engine.session_allowlist = self.session_allowlist

    def remember_rule(
        self,
        tool_name: str,
        decision: str,
        *,
        persist: bool = True,
    ) -> bool:
        """Save a per-tool rule for future runs (and optionally persist JSON)."""
        saved = self.rule_store.set(tool_name, decision, persist=persist)
        if saved:
            self.engine.rule_store = self.rule_store
        return saved


__all__ = [
    "ALLOW",
    "ASK",
    "DENY",
    "ONCE",
    "REJECTED",
    "SESSION",
    "ApprovalManager",
    "ApprovalOutcome",
    "ApprovalRequest",
    "PermissionDecision",
    "PermissionEngine",
    "PermissionPolicy",
    "PermissionRequest",
]
