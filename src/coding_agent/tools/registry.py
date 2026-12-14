"""Tool registry: schemas, risk levels, and dispatch for every agent tool.

The registry is the single source of truth describing what tools exist, what
arguments they take (JSON Schema, for native LLM tool-calling), how risky they
are (for the permission policy), and how to invoke them. Adding a tool means
registering one ``ToolSpec`` here — nodes, the agent loop, and the approval
flow all consume the registry instead of hard-coding function names.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from . import edit_ops, file_ops, formatting, project, terminal, web

RISK_READ = "read"
RISK_WRITE = "write"
RISK_EXECUTE = "execute"
RISK_DESTRUCTIVE = "destructive"

# Curated starter set exposed to the dynamic LLM tool loop. The registry still
# knows every tool; keeping the LLM-facing surface small makes tool selection
# more reliable and keeps destructive operations out of the autonomous loop.
STARTER_TOOL_NAMES: tuple[str, ...] = (
    "list_directory",
    "get_project_structure",
    "read_file",
    "search_project",
    "find_function_or_class",
    "get_file_diff",
    "create_file",
    "replace_text",
    "run_tests",
    "run_command",
)


@dataclass(frozen=True)
class ToolSpec:
    """Description of one callable tool."""

    name: str
    description: str
    parameters: dict[str, Any]
    risk: str
    handler: Callable[..., dict[str, Any]]
    approval_stage: str | None = None
    operation: str | None = None
    read_only: bool = False


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


_JSON_TYPE_CHECKS: dict[str, Callable[[Any], bool]] = {
    "string": lambda value: isinstance(value, str),
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": lambda value: isinstance(value, (int, float))
    and not isinstance(value, bool),
    "boolean": lambda value: isinstance(value, bool),
    "array": lambda value: isinstance(value, list),
    "object": lambda value: isinstance(value, dict),
    "null": lambda value: value is None,
}


def validate_tool_arguments(spec: ToolSpec, arguments: dict[str, Any]) -> list[str]:
    """Validate arguments against a tool's JSON schema.

    The schema subset used by this project is intentionally small (object,
    required keys, primitive types, enum, and ``additionalProperties``), which
    is enough to reject malformed LLM tool calls without pulling in a schema
    dependency.
    """
    if not isinstance(arguments, dict):
        return ["Tool arguments must be a JSON object."]

    schema = spec.parameters or {}
    properties: dict[str, Any] = schema.get("properties", {})
    required: list[str] = schema.get("required", [])
    errors: list[str] = []

    for name in required:
        if name not in arguments:
            errors.append(f"Missing required argument: {name}")

    if schema.get("additionalProperties") is False:
        for name in arguments:
            if name not in properties:
                errors.append(f"Unexpected argument: {name}")

    for name, value in arguments.items():
        rule = properties.get(name)
        if not isinstance(rule, dict):
            continue
        expected = rule.get("type")
        if isinstance(expected, str):
            checker = _JSON_TYPE_CHECKS.get(expected)
            if checker is not None and not checker(value):
                errors.append(
                    f"Argument '{name}' must be of type {expected}, "
                    f"got {type(value).__name__}"
                )
                continue
        enum_values = rule.get("enum")
        if isinstance(enum_values, list) and value not in enum_values:
            errors.append(
                f"Argument '{name}' must be one of {enum_values}, got {value!r}"
            )

    return errors


_PATH_PROP = {
    "type": "string",
    "description": "File or directory path (relative to the project or absolute)",
}
_BASE_PROP = {
    "type": "string",
    "description": "Approved project directory the path is relative to",
}


@dataclass
class ToolRegistry:
    """Registry of all tools available to the agent."""

    _tools: dict[str, ToolSpec] = field(default_factory=dict)

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def all(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def by_operation(self, operation: str) -> ToolSpec | None:
        for spec in self._tools.values():
            if spec.operation == operation:
                return spec
        return None

    def read_only_tools(self) -> list[ToolSpec]:
        return [spec for spec in self._tools.values() if spec.read_only]

    def select(self, names: Iterable[str]) -> list[ToolSpec]:
        """Return registered specs for ``names`` in the requested order."""
        return [self._tools[name] for name in names if name in self._tools]

    def openai_tools(
        self,
        *,
        read_only_only: bool = False,
        names: Iterable[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Return tool definitions in OpenAI/Groq function-calling format.

        ``names`` restricts the result to a curated subset (e.g. the starter
        tool set); ``read_only_only`` preserves the legacy read-only filter.
        """
        if names is not None:
            specs = self.select(names)
        elif read_only_only:
            specs = self.read_only_tools()
        else:
            specs = self.all()
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                },
            }
            for spec in specs
        ]

    def dispatch(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        base: str | Path | None = None,
    ) -> dict[str, Any]:
        """Invoke a tool by name with validated keyword arguments."""
        spec = self.get(name)
        if spec is None:
            return {"success": False, "error": f"Unknown tool: {name}", "tool": name}
        kwargs = dict(arguments)
        if "base" in spec.parameters.get("properties", {}):
            if base is not None and not kwargs.get("base"):
                kwargs["base"] = str(base)
            elif isinstance(kwargs.get("base"), Path):
                kwargs["base"] = str(kwargs["base"])
        errors = validate_tool_arguments(spec, kwargs)
        if errors:
            return {
                "success": False,
                "error": f"Invalid arguments for {name}: " + "; ".join(errors),
                "invalid_arguments": errors,
                "tool": name,
            }
        try:
            return spec.handler(**kwargs)
        except TypeError as exc:
            return {
                "success": False,
                "error": f"Invalid arguments for {name}: {exc}",
                "tool": name,
            }
        except Exception as exc:  # noqa: BLE001
            return {"success": False, "error": str(exc), "tool": name}


def _build_registry() -> ToolRegistry:
    registry = ToolRegistry()

    def add(spec: ToolSpec) -> None:
        registry.register(spec)

    # -- project exploration (read-only) ------------------------------------
    add(
        ToolSpec(
            name="list_directory",
            description="List the immediate contents of a directory.",
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            risk=RISK_READ,
            handler=project.list_directory,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="find_files",
            description="Find files matching a glob pattern under a directory.",
            parameters=_schema(
                {"path": _PATH_PROP, "pattern": {"type": "string"}, "base": _BASE_PROP},
                ["path", "pattern"],
            ),
            risk=RISK_READ,
            handler=project.find_files,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="get_project_structure",
            description="Build a nested representation of the project structure.",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "base": _BASE_PROP,
                    "max_depth": {"type": "integer", "default": 3},
                },
                ["path"],
            ),
            risk=RISK_READ,
            handler=project.get_project_structure,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="get_file_metadata",
            description="Return metadata (size, modified time, type) for a path.",
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            risk=RISK_READ,
            handler=project.get_file_metadata,
            read_only=True,
        )
    )

    # -- file reading / searching (read-only) -------------------------------
    add(
        ToolSpec(
            name="read_file",
            description="Read the complete contents of a file.",
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            risk=RISK_READ,
            handler=file_ops.read_file,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="read_file_lines",
            description="Read a specific range of lines (1-based, inclusive) from a file.",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "start_line": {"type": "integer"},
                    "end_line": {"type": "integer"},
                    "base": _BASE_PROP,
                },
                ["path", "start_line", "end_line"],
            ),
            risk=RISK_READ,
            handler=file_ops.read_file_lines,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="search_in_file",
            description="Search for a word or phrase in a file, returning matching lines.",
            parameters=_schema(
                {"path": _PATH_PROP, "query": {"type": "string"}, "base": _BASE_PROP},
                ["path", "query"],
            ),
            risk=RISK_READ,
            handler=file_ops.search_in_file,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="search_project",
            description="Search for a word or phrase across all text files in a directory tree.",
            parameters=_schema(
                {"path": _PATH_PROP, "query": {"type": "string"}, "base": _BASE_PROP},
                ["path", "query"],
            ),
            risk=RISK_READ,
            handler=file_ops.search_project,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="find_function_or_class",
            description="Find a function or class definition by name in a file.",
            parameters=_schema(
                {"path": _PATH_PROP, "name": {"type": "string"}, "base": _BASE_PROP},
                ["path", "name"],
            ),
            risk=RISK_READ,
            handler=file_ops.find_function_or_class,
            read_only=True,
        )
    )

    # -- formatting / syntax (read-only checks) -----------------------------
    add(
        ToolSpec(
            name="detect_language",
            description="Detect a source language from a file extension or shebang.",
            parameters=_schema({"path": _PATH_PROP}, ["path"]),
            risk=RISK_READ,
            handler=lambda path: {
                "language": formatting.detect_language(path),
                "error": None,
            },
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="validate_syntax",
            description="Validate syntax of proposed content for a file before writing.",
            parameters=_schema(
                {"path": _PATH_PROP, "content": {"type": "string"}},
                ["path", "content"],
            ),
            risk=RISK_READ,
            handler=formatting.validate_syntax,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="check_python_syntax",
            description="Check Python syntax of a file by compiling it.",
            parameters=_schema({"path": _PATH_PROP}, ["path"]),
            risk=RISK_READ,
            handler=terminal.check_python_syntax,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="check_source_syntax",
            description="Check syntax for supported source languages.",
            parameters=_schema({"path": _PATH_PROP}, ["path"]),
            risk=RISK_READ,
            handler=terminal.check_source_syntax,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="get_file_diff",
            description="Generate a unified diff between current and proposed content without writing.",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "proposed_content": {"type": "string"},
                    "base": _BASE_PROP,
                },
                ["path", "proposed_content"],
            ),
            risk=RISK_READ,
            handler=edit_ops.get_file_diff,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="preview_delete",
            description="Describe what a deletion would remove (counts, size, paths) without deleting.",
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            risk=RISK_READ,
            handler=edit_ops.preview_delete,
            read_only=True,
        )
    )

    # -- web research (read-only) -------------------------------------------
    add(
        ToolSpec(
            name="tavily_search",
            description="Perform a focused web search using Tavily.",
            parameters=_schema(
                {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer", "default": 5},
                },
                ["query"],
            ),
            risk=RISK_READ,
            handler=web.tavily_search,
            read_only=True,
        )
    )

    # -- terminal execution --------------------------------------------------
    add(
        ToolSpec(
            name="run_command",
            description="Run a shell command and capture its output.",
            parameters=_schema(
                {
                    "command": {"type": "string"},
                    "working_directory": {"type": "string"},
                },
                ["command"],
            ),
            risk=RISK_EXECUTE,
            handler=terminal.run_command,
        )
    )
    add(
        ToolSpec(
            name="run_tests",
            description="Run the available test runner (pytest or unittest) in a directory.",
            parameters=_schema({"working_directory": {"type": "string"}}, []),
            risk=RISK_EXECUTE,
            handler=terminal.run_tests,
        )
    )

    # -- file modification (approval-gated operations) -----------------------
    add(
        ToolSpec(
            name="replace_text",
            description="Replace exact text in a file (must appear exactly once by default).",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "old_text": {"type": "string"},
                    "new_text": {"type": "string"},
                    "base": _BASE_PROP,
                    "require_exact_match": {"type": "boolean", "default": True},
                },
                ["path", "old_text", "new_text"],
            ),
            risk=RISK_WRITE,
            handler=edit_ops.replace_text,
            approval_stage="edit_file",
            operation="REPLACE_TEXT",
        )
    )
    add(
        ToolSpec(
            name="replace_lines",
            description="Replace a range of lines (1-based, inclusive) with new content.",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "start_line": {"type": "integer"},
                    "end_line": {"type": "integer"},
                    "new_content": {"type": "string"},
                    "base": _BASE_PROP,
                },
                ["path", "start_line", "end_line", "new_content"],
            ),
            risk=RISK_WRITE,
            handler=edit_ops.replace_lines,
            approval_stage="replace_content",
            operation="REPLACE_LINES",
        )
    )
    add(
        ToolSpec(
            name="insert_lines",
            description="Insert content before the given line (1-based).",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "line_number": {"type": "integer"},
                    "content": {"type": "string"},
                    "base": _BASE_PROP,
                },
                ["path", "line_number", "content"],
            ),
            risk=RISK_WRITE,
            handler=edit_ops.insert_lines,
            approval_stage="insert_content",
            operation="INSERT_LINES",
        )
    )
    add(
        ToolSpec(
            name="create_file",
            description="Create a new file with complete content (idempotent if content matches).",
            parameters=_schema(
                {"path": _PATH_PROP, "content": {"type": "string"}, "base": _BASE_PROP},
                ["path", "content"],
            ),
            risk=RISK_WRITE,
            handler=edit_ops.create_file,
            approval_stage="create_file",
            operation="CREATE_FILE",
        )
    )
    add(
        ToolSpec(
            name="delete_file",
            description="Delete a single file after backing it up.",
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            risk=RISK_DESTRUCTIVE,
            handler=edit_ops.delete_file,
            approval_stage="delete_file",
            operation="DELETE_FILE",
        )
    )
    add(
        ToolSpec(
            name="delete_directory",
            description="Delete a directory tree after backing it up (refuses the project root).",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "base": _BASE_PROP,
                    "recursive": {"type": "boolean", "default": True},
                },
                ["path"],
            ),
            risk=RISK_DESTRUCTIVE,
            handler=edit_ops.delete_directory,
            approval_stage="delete_folder",
        )
    )
    add(
        ToolSpec(
            name="delete_path",
            description="Delete a file, folder, or (with allow_project_root) the whole project.",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "base": _BASE_PROP,
                    "allow_project_root": {"type": "boolean", "default": False},
                },
                ["path"],
            ),
            risk=RISK_DESTRUCTIVE,
            handler=edit_ops.delete_path,
            approval_stage="delete_folder",
            operation="DELETE_PATH",
        )
    )

    return registry


REGISTRY = _build_registry()
