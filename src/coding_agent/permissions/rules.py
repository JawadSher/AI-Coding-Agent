"""Configurable rules used by the permission engine.

The policy examples in ``upgrades.md`` are defaults, not hard-coded universal
rules. This module keeps path, command, and saved-rule classification in one
place so :class:`coding_agent.permissions.engine.PermissionEngine` can apply a
configurable :class:`PermissionRules` object.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from ..config import PERMISSION_SECRET_POLICY

ALLOW = "allow"
ASK = "ask"
DENY = "deny"

DECISIONS = frozenset({ALLOW, ASK, DENY})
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

DEPENDENCY_INSTALL_PATTERNS: tuple[str, ...] = (
    r"\bpip3?\s+install\b",
    r"\bpython(?:3|\.exe)?\s+-m\s+pip\s+install\b",
    r"\buv\s+(?:add|sync)\b",
    r"\buv\s+pip\s+install\b",
    r"\bpoetry\s+(?:add|install)\b",
    r"\bpipenv\s+install\b",
    r"\bnpm\s+(?:install|i|ci)\b",
    r"\byarn\s+(?:add|install)\b",
    r"\bpnpm\s+(?:add|install)\b",
    r"\bcargo\s+install\b",
    r"\bgo\s+get\b",
    r"\bgem\s+install\b",
    r"\bcomposer\s+require\b",
    r"\b(?:apt|apt-get|brew|choco|winget)\s+install\b",
)

POTENTIALLY_DESTRUCTIVE_PATTERNS: tuple[str, ...] = (
    r"\brm\s+(?!-[a-z]*r[a-z]*f\b)\S+",
    r"\bmv\s+\S+",
    r"\b(?:del|erase)\s+\S+",
    r"\b(?:rd|rmdir)\s+\S+",
    r"\bRemove-Item\b",
    r"\bgit\s+reset\s+--hard\b",
    r"\bgit\s+clean\b",
    r"\bgit\s+checkout\s+--\b",
    r"\bgit\s+restore\b",
    r"\bgit\s+(?:commit|push|merge|rebase|tag)\b",
    r"\bgit\s+push\b.*(?:--force|-f\b)",
    r"\bgit\s+branch\b.*(?:-D\b|--delete\s+--force)",
    r"\btruncate\b",
    r"\bshred\b",
    r"\bdrop\s+(?:table|database)\b",
    r"\bpip\s+uninstall\b",
    r"\buv\s+remove\b",
    r"\bnpm\s+uninstall\b",
    r"\bcargo\s+clean\b",
    r"\bmake\s+clean\b",
    r"\btaskkill\b",
    r"\bStop-Process\b",
    r"\bSet-ExecutionPolicy\b",
)

# Commands that are safe enough to run as validation without prompting in
# ``ask`` mode. Shell composition is rejected separately, so a safe prefix
# cannot be chained with a destructive command.
SAFE_VALIDATION_PATTERNS: tuple[str, ...] = (
    r"^(?:python|python3|py)(?:\.exe)?\s+-m\s+(?:pytest|unittest|compileall|black|ruff|mypy)(?:\s+.*)?$",
    r"^(?:pytest|py\.test|tox|nox|ruff|black|mypy|flake8|isort|pylint)(?:\s+.*)?$",
    r"^uv\s+run\s+(?:(?:python|python3|py)(?:\.exe)?\s+-m\s+)?(?:pytest|unittest|compileall|black|ruff|mypy|flake8|isort|pylint|tox|nox)(?:\s+.*)?$",
    r"^poetry\s+run\s+(?:pytest|black|ruff|mypy|flake8|isort)(?:\s+.*)?$",
    r"^(?:npm|pnpm|yarn)\s+(?:test|run\s+(?:test|lint|typecheck|check|build))(?:\s+.*)?$",
    r"^cargo\s+(?:test|check|clippy|fmt\s+--check)(?:\s+.*)?$",
    r"^go\s+(?:test|vet|build)(?:\s+.*)?$",
    r"^dotnet\s+(?:test|build)(?:\s+.*)?$",
    r"^git\s+(?:status|diff|log|show|branch)(?:\s+.*)?$",
)

_SHELL_UNSAFE = re.compile(r"[;&|<>`$\n\r]")
_COMPILED_DANGEROUS = tuple(
    re.compile(pattern, re.IGNORECASE) for pattern in DANGEROUS_COMMAND_PATTERNS
)
_COMPILED_INSTALL = tuple(
    re.compile(pattern, re.IGNORECASE) for pattern in DEPENDENCY_INSTALL_PATTERNS
)
_COMPILED_POTENTIALLY_DESTRUCTIVE = tuple(
    re.compile(pattern, re.IGNORECASE) for pattern in POTENTIALLY_DESTRUCTIVE_PATTERNS
)
_COMPILED_SAFE = tuple(
    re.compile(pattern, re.IGNORECASE) for pattern in SAFE_VALIDATION_PATTERNS
)

_SECRET_BASENAMES = frozenset(
    {
        ".envrc",
        ".npmrc",
        ".pypirc",
        ".netrc",
        ".git-credentials",
        ".htpasswd",
        ".bash_history",
        ".zsh_history",
        ".python_history",
        "credentials",
        "credentials.json",
        "secrets",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
        "kubeconfig",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
    }
)
_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")
_SECRET_PATH_PARTS = frozenset({".ssh", ".aws", ".gnupg"})
_PUBLIC_ENV_SUFFIXES = frozenset({"example", "sample", "template", "dist", "defaults"})
_PROTECTED_PROJECT_PARTS = frozenset({".git", ".ssh", ".aws"})
_WINDOWS_PROTECTED_DEFAULTS = (
    r"C:\Windows",
    r"C:\Program Files",
    r"C:\Program Files (x86)",
    r"C:\ProgramData",
)
_POSIX_PROTECTED_DEFAULTS = (
    "/etc",
    "/usr",
    "/bin",
    "/sbin",
    "/boot",
    "/dev",
    "/proc",
    "/sys",
    "/root",
    "/var/lib",
    "/System",
    "/Library",
)


def _default_protected_directories() -> tuple[str, ...]:
    directories: list[str] = list(_POSIX_PROTECTED_DEFAULTS)
    for env_name in (
        "SystemRoot",
        "windir",
        "ProgramFiles",
        "ProgramFiles(x86)",
        "ProgramData",
    ):
        value = os.getenv(env_name)
        if value:
            directories.append(value)
    directories.extend(_WINDOWS_PROTECTED_DEFAULTS)
    # Preserve order while removing duplicates (case-insensitively on Windows).
    seen: set[str] = set()
    unique: list[str] = []
    for directory in directories:
        key = _path_key(directory)
        if key and key not in seen:
            seen.add(key)
            unique.append(directory)
    return tuple(unique)


def _path_key(path: str | Path) -> str:
    """Return a comparison-friendly absolute path key."""
    try:
        resolved = Path(path).expanduser().resolve(strict=False)
        text = str(resolved)
    except Exception:  # noqa: BLE001 - malformed paths simply never match
        text = str(path)
    return text.replace("\\", "/").rstrip("/").lower()


def _is_under(candidate_key: str, root_key: str) -> bool:
    if not candidate_key or not root_key:
        return False
    return candidate_key == root_key or candidate_key.startswith(root_key + "/")


def is_dangerous_command(
    command: str,
    patterns: tuple[str, ...] | None = None,
) -> bool:
    """Return True when a shell command matches the dangerous denylist."""
    text = command or ""
    if patterns is None:
        return any(pattern.search(text) for pattern in _COMPILED_DANGEROUS)
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def is_dependency_install_command(command: str) -> bool:
    """Return True when a command installs or updates dependencies."""
    return any(pattern.search(command or "") for pattern in _COMPILED_INSTALL)


def is_potentially_destructive_command(command: str) -> bool:
    """Return True for non-denylisted commands that can still destroy work."""
    return any(
        pattern.search(command or "") for pattern in _COMPILED_POTENTIALLY_DESTRUCTIVE
    )


def is_safe_validation_command(
    command: str,
    extra_patterns: tuple[str, ...] = (),
) -> bool:
    """Return True for a standalone test/lint/typecheck/status command."""
    text = (command or "").strip()
    if not text or _SHELL_UNSAFE.search(text):
        return False
    patterns = _COMPILED_SAFE + tuple(
        re.compile(pattern, re.IGNORECASE) for pattern in extra_patterns
    )
    return any(pattern.search(text) for pattern in patterns)


def _is_allowlisted_secret(path: str, allowlist: tuple[str, ...]) -> bool:
    if not allowlist:
        return False
    raw = str(path).replace("\\", "/")
    key = _path_key(path)
    name = Path(raw).name.lower()
    for entry in allowlist:
        pattern = str(entry).replace("\\", "/").lower()
        if not pattern:
            continue
        if fnmatch.fnmatch(raw.lower(), pattern):
            return True
        if fnmatch.fnmatch(key, pattern):
            return True
        if fnmatch.fnmatch(name, pattern):
            return True
    return False


def is_secret_path(
    path: str | Path,
    *,
    allowlist: tuple[str, ...] = (),
) -> bool:
    """Return True for files commonly holding credentials or secrets."""
    if path is None:
        return False
    raw = str(path).strip().strip("\"'")
    if not raw:
        return False
    if _is_allowlisted_secret(raw, allowlist):
        return False

    pure = Path(raw.replace("\\", "/"))
    name = pure.name.lower()
    if not name:
        return False

    # Public templates such as .env.example are safe to read.
    if name.startswith(".env"):
        suffix = name[5:] if name.startswith(".env.") else ""
        if suffix:
            suffix = suffix.lstrip(".")
            if suffix in _PUBLIC_ENV_SUFFIXES:
                return False
        return True
    if name in _SECRET_BASENAMES:
        return True
    if name.startswith("id_") and name.endswith(".pub"):
        return False
    if any(name.endswith(suffix) for suffix in _SECRET_SUFFIXES):
        return True
    lowered_parts = {part.lower() for part in pure.parts}
    if lowered_parts & _SECRET_PATH_PARTS:
        return True
    return False


def is_protected_path(
    path: str | Path,
    protected_directories: tuple[str, ...],
) -> bool:
    """Return True when ``path`` is inside a protected system directory."""
    key = _path_key(path)
    return any(
        _is_under(key, _path_key(directory)) for directory in protected_directories
    )


def is_protected_project_path(path: str | Path) -> bool:
    """Return True when a path targets protected project internals (e.g. .git)."""
    raw = str(path).replace("\\", "/")
    parts = {part.lower() for part in Path(raw).parts}
    return bool(parts & _PROTECTED_PROJECT_PARTS)


def _command_tokens(command: str) -> list[str]:
    tokens = re.split(r"[\s\"'`=;,|&()<>]+", command or "")
    cleaned: list[str] = []
    for token in tokens:
        token = token.strip("[]{}")
        if not token:
            continue
        cleaned.append(token)
        # Handle forms such as HEAD:.env; never treat URL schemes as paths.
        if (
            ":" in token
            and "://" not in token
            and not re.match(r"^[a-zA-Z]:[\\/]", token)
        ):
            tail = token.rsplit(":", 1)[-1].strip()
            if tail:
                cleaned.append(tail)
    return cleaned


def command_references_secret_path(
    command: str,
    *,
    allowlist: tuple[str, ...] = (),
) -> str | None:
    """Return the first secret path referenced by a shell command, if any."""
    for token in _command_tokens(command):
        if is_secret_path(token, allowlist=allowlist):
            return token
    return None


def command_protected_path(
    command: str,
    protected_directories: tuple[str, ...],
) -> str | None:
    """Return the first protected-system path referenced by a command."""
    for token in _command_tokens(command):
        if token.lower() in {"/dev/null", "/dev/stdout", "/dev/stderr"}:
            continue
        if not _looks_like_path(token):
            continue
        if is_protected_path(token, protected_directories):
            return token
    return None


def _looks_like_path(token: str) -> bool:
    if not token or "://" in token:
        return False
    if token.startswith(("/", "\\", "./", "../", "~", ".\\", "..\\")):
        return True
    if re.match(r"^[a-zA-Z]:[\\/]", token):
        return True
    return "/" in token or "\\" in token or token in {"..", "."}


def command_path_tokens(command: str) -> list[str]:
    """Return path-like tokens from a shell command for boundary checks."""
    return [
        token
        for token in _command_tokens(command)
        if _looks_like_path(token) and "://" not in token
    ]


@dataclass
class PermissionRules:
    """Configurable policy rules consumed by the permission engine.

    Security denials (project boundary, secret files, protected paths, and
    dangerous commands) are evaluated before ``tool_overrides`` so a saved rule
    or caller-supplied override cannot bypass them.
    """

    dangerous_command_patterns: tuple[str, ...] = DANGEROUS_COMMAND_PATTERNS
    dependency_install_patterns: tuple[str, ...] = DEPENDENCY_INSTALL_PATTERNS
    potentially_destructive_patterns: tuple[str, ...] = POTENTIALLY_DESTRUCTIVE_PATTERNS
    safe_validation_patterns: tuple[str, ...] = SAFE_VALIDATION_PATTERNS
    secret_file_policy: str = field(default_factory=lambda: PERMISSION_SECRET_POLICY)
    secret_allowlist: tuple[str, ...] = ()
    secret_policy: str | None = None  # readable alias for secret_file_policy
    protected_directories: tuple[str, ...] = field(
        default_factory=_default_protected_directories
    )
    tool_overrides: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.secret_policy is not None:
            self.secret_file_policy = self.secret_policy
        self.secret_file_policy = (self.secret_file_policy or "deny").strip().lower()
        if self.secret_file_policy not in {ALLOW, ASK, DENY}:
            self.secret_file_policy = DENY
        normalized: dict[str, str] = {}
        for key, value in (self.tool_overrides or {}).items():
            decision = str(value).strip().lower()
            if decision in DECISIONS:
                normalized[str(key)] = decision
        self.tool_overrides = normalized
        # Keep the compatibility alias in sync so copies of this rules object
        # cannot revert an explicit ``secret_file_policy`` override.
        self.secret_policy = self.secret_file_policy

    def dangerous(self, command: str) -> bool:
        return is_dangerous_command(command, self.dangerous_command_patterns)

    def dependency_install(self, command: str) -> bool:
        text = command or ""
        return any(
            re.search(pattern, text, re.IGNORECASE)
            for pattern in self.dependency_install_patterns
        )

    def potentially_destructive(self, command: str) -> bool:
        text = command or ""
        return any(
            re.search(pattern, text, re.IGNORECASE)
            for pattern in self.potentially_destructive_patterns
        )

    def safe_validation(self, command: str) -> bool:
        return is_safe_validation_command(command, self.safe_validation_patterns)

    def secret_path(self, path: str | Path) -> bool:
        return is_secret_path(path, allowlist=self.secret_allowlist)


@dataclass
class PermissionRuleStore:
    """Optional JSON-backed storage for future saved permission rules.

    The file format is ``{"tool_decisions": {"tool_name": "allow"}}``. Missing
    or malformed files are treated as an empty store so loading never breaks
    the agent.
    """

    path: Path | str | None = None
    tool_decisions: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.path is not None:
            self.path = Path(self.path).expanduser()
        self._load()

    def _load(self) -> None:
        if self.path is None or not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError, json.JSONDecodeError:
            return
        if not isinstance(raw, dict):
            return
        entries = raw.get("tool_decisions", raw)
        if not isinstance(entries, dict):
            return
        for name, decision in entries.items():
            value = str(decision).strip().lower()
            if isinstance(name, str) and name and value in DECISIONS:
                self.tool_decisions[name] = value

    def get(self, tool_name: str) -> str | None:
        return self.tool_decisions.get(tool_name)

    def set(
        self,
        tool_name: str,
        decision: str,
        *,
        persist: bool = True,
    ) -> bool:
        value = str(decision).strip().lower()
        if not tool_name or value not in DECISIONS:
            return False
        self.tool_decisions[tool_name] = value
        if persist and self.path is not None:
            return self.save()
        return True

    def save(self) -> bool:
        if self.path is None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = self.path.with_suffix(self.path.suffix + ".tmp")
            payload = {"tool_decisions": self.tool_decisions}
            temp_path.write_text(
                json.dumps(payload, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            temp_path.replace(self.path)
            return True
        except OSError:
            return False


def rule_store_from_mapping(
    values: Mapping[str, Any] | None,
) -> PermissionRuleStore:
    store = PermissionRuleStore()
    if values:
        for name, decision in values.items():
            store.set(str(name), str(decision), persist=False)
    return store
