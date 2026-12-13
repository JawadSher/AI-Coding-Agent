"""LangGraph nodes implementing the AI coding agent workflow."""

from __future__ import annotations

import re
import json
from pathlib import Path
from typing import Any

from langgraph.types import interrupt

from ..config import MAX_RETRIES
from ..llm import LLMClient
from ..state import AgentState
from ..tools import edit_ops, file_ops, project, terminal, web


def user_input(state: AgentState) -> AgentState:
    """Accept the developer's input through the terminal."""
    request = input(
        "\nEnter your request (project directory, file path, error message, or coding request)\n"
        "Type 'exit', 'quit', or 'q' to exit: "
    ).strip()

    if request.lower() in {"exit", "quit", "q"}:
        print("Exiting the AI Coding Agent. Goodbye!")
        state.user_request = ""
        state.execution_status = "exited"
        return state

    state.user_request = request
    answer = input(
        "\nApprove targeted code modifications for this run? (yes/no): "
    ).strip().lower()
    state.approval_status = "approved" if answer in {"y", "yes"} else "rejected"
    state.execution_status = "running"
    return state


def analyze_request(state: AgentState) -> AgentState:
    """Determine whether the input is a directory, file, error message, or coding request."""
    llm = LLMClient()
    prompt = (
        "Classify the following user input into one of: directory, file, error, request.\n"
        "Input: {request}\n"
        "Respond with only the category name."
    ).format(request=state.user_request)
    try:
        category = llm.chat(
            [{"role": "user", "content": prompt}],
            log_section="1. Request Analysis",
        ).strip().lower()
    except Exception as exc:  # noqa: BLE001
        category = "request"
        state.execution_status = f"failed: {exc}"

    # Heuristic overrides based on the raw input
    text = state.user_request
    if os_path_exists(text):
        if os_path_is_dir(text):
            category = "directory"
        elif os_path_is_file(text):
            category = "file"
    if "Traceback" in text or "Error:" in text or "Exception" in text:
        category = "error"

    state.execution_status = f"analyzed: {category}"
    # Store category in a lightweight way via the state's extra fields isn't possible with pydantic,
    # so we stash it in dependency_info for now.
    state.dependency_info["input_category"] = category
    return state


def os_path_exists(text: str) -> bool:
    from pathlib import Path

    return Path(text).exists()


def os_path_is_dir(text: str) -> bool:
    from pathlib import Path

    return Path(text).is_dir()


def os_path_is_file(text: str) -> bool:
    from pathlib import Path

    return Path(text).is_file()


def extract_target_file(text: str) -> Path | None:
    """Extract an existing file path from raw terminal or traceback text."""
    candidates: list[str] = []

    for match in re.findall(r'"([^"]+\.[A-Za-z0-9]+)"', text):
        candidates.append(match)
    for match in re.findall(r"'([^']+\.[A-Za-z0-9]+)'", text):
        candidates.append(match)

    windows_paths = re.findall(
        r"\b[A-Z]:\\[^ \t\r\n\"'<>|]+",
        text,
        flags=re.IGNORECASE,
    )
    candidates.extend(windows_paths)

    unix_paths = re.findall(r"(?:^|[\s])(/[^ \t\r\n\"'<>]+)", text)
    candidates.extend(unix_paths)

    for candidate in candidates:
        normalized = candidate.strip().rstrip(".,;:")
        path = Path(normalized)
        if path.is_file():
            return path.resolve()

    direct = text.strip().strip("\"'")
    direct_path = Path(direct)
    if direct_path.is_file():
        return direct_path.resolve()

    return None


def inspect_project(state: AgentState) -> AgentState:
    """Explore the project structure and gather dependency/config information."""
    target = state.user_request
    target_path = Path(target)
    traceback_match = re.search(r'File "([^"]+)", line ', target)
    traceback_file = Path(traceback_match.group(1)).resolve() if traceback_match else None
    if not (traceback_file and traceback_file.is_file()):
        traceback_file = extract_target_file(target)

    if traceback_file and traceback_file.is_file():
        state.current_file = str(traceback_file)
    elif target_path.is_file():
        state.current_file = str(target_path.resolve())

    # Determine the project directory to inspect.
    if traceback_file and traceback_file.is_file():
        project_dir = str(traceback_file.parent)
        current = traceback_file.parent
        while current != current.parent:
            if any(
                (current / marker).exists()
                for marker in ("pyproject.toml", "package.json", "requirements.txt", ".git")
            ):
                project_dir = str(current)
                break
            current = current.parent
    elif Path(target).is_dir():
        project_dir = str(Path(target).resolve())
    elif Path(target).is_file():
        project_dir = str(Path(target).resolve().parent)
    else:
        project_dir = str(Path.cwd())

    state.project_directory = project_dir

    structure = project.get_project_structure(project_dir, max_depth=3)
    state.dependency_info["structure"] = structure.get("structure", {})
    if structure.get("error"):
        state.dependency_info["structure_error"] = structure["error"]

    # Look for common config/dependency files
    config_files = [
        "requirements.txt",
        "pyproject.toml",
        "Pipfile",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "tsconfig.json",
        ".python-version",
        "Dockerfile",
        "docker-compose.yml",
    ]
    found_configs: dict[str, Any] = {}
    for cfg in config_files:
        result = file_ops.read_file(cfg, base=project_dir)
        if not result.get("error") and result.get("content"):
            found_configs[cfg] = result["content"][:2000]  # truncate to limit tokens
    state.dependency_info["config_files"] = found_configs

    if state.current_file:
        source = file_ops.read_file(state.current_file)
        if not source.get("error"):
            state.relevant_code_snippets = [source["content"]]
            state.dependency_info["target_file"] = state.current_file

    state.execution_status = "project_inspected"
    return state


def investigate_error(state: AgentState) -> AgentState:
    """Analyze terminal errors/tracebacks and inspect relevant code."""
    error = state.error_message or state.user_request
    if not error:
        state.execution_status = "no_error_to_investigate"
        return state

    llm = LLMClient()
    prompt = (
        "Analyze the following error/traceback. Extract file paths, function names, "
        "module names, and line numbers. Identify the most likely source file and root cause.\n\n"
        "Error:\n{error}\n\nRespond concisely."
    ).format(error=error)
    try:
        analysis = llm.chat(
            [{"role": "user", "content": prompt}],
            log_section="2. Error Investigation",
        )
        state.root_cause = analysis
    except Exception as exc:  # noqa: BLE001
        state.root_cause = f"LLM analysis failed: {exc}"

    state.execution_status = "error_investigated"
    return state


def research_problem(state: AgentState) -> AgentState:
    """Optionally research the problem using Tavily web search."""
    query = state.root_cause or state.user_request
    if not query:
        state.execution_status = "nothing_to_research"
        return state

    result = web.tavily_search(query, max_results=5)
    if result.get("error"):
        state.execution_status = f"research_failed: {result['error']}"
        return state

    summaries = []
    for item in result.get("results", []):
        summaries.append(f"- {item['title']}: {item['content'][:300]} ({item['url']})")
    state.research_results = summaries
    state.execution_status = "researched"
    return state


def propose_solution(state: AgentState) -> AgentState:
    """Propose a solution based on gathered information."""
    llm = LLMClient()
    target_file = state.dependency_info.get("target_file") or state.current_file
    target_content = (
        "\n\n".join(state.relevant_code_snippets)
        if state.relevant_code_snippets
        else ""
    )
    context = {
        "user_request": state.user_request,
        "project_directory": state.project_directory,
        "error_message": state.error_message,
        "root_cause": state.root_cause,
        "target_file": target_file,
        "target_file_content": target_content,
        "config_files": state.dependency_info.get("config_files", {}),
        "research_results": state.research_results,
    }
    prompt = (
        "You are a senior AI coding agent. Based on the following context, investigate and propose targeted fixes.\n"
        "First resolve the reported problem. Then inspect the complete target file content and identify every "
        "distinct bug or syntax risk in that file, not only the bug named in the error or request.\n"
        "Return only genuine defects supported by the file content. Describe each problem, exact file and line "
        "section, why it is incorrect, the proposed edit, and the expected result. Do NOT modify files yet.\n"
        "If the target file is not identified or is outside the approved project, explain what is missing instead "
        "of guessing.\n\n"
        "Context:\n{context}"
    ).format(context=context)
    try:
        proposal = llm.chat(
            [{"role": "user", "content": prompt}],
            log_section="3. Proposed Solution",
        )
        state.proposed_changes = proposal
    except Exception as exc:  # noqa: BLE001
        state.proposed_changes = f"Proposal generation failed: {exc}"
        state.execution_status = "proposal_failed"

    state.execution_status = "solution_proposed"
    return state


def request_approval(state: AgentState) -> AgentState:
    """Display the proposal; approval is requested once for the whole run."""
    print("\n" + "=" * 60)
    print("PROPOSED SOLUTION:")
    print(state.proposed_changes or "(no proposal)")
    print("=" * 60)

    if state.approval_status == "pending":
        answer = input("\nApprove targeted changes for this run? (yes/no): ").strip().lower()
        state.approval_status = "approved" if answer in {"y", "yes"} else "rejected"
    return state


def apply_changes(state: AgentState) -> AgentState:
    """Apply the approved changes using targeted file edits."""
    if state.approval_status != "approved":
        state.execution_status = "changes_not_approved"
        return state

    llm = LLMClient()
    prompt = (
        "Generate a JSON array of exact file edit operations for the proposed solution below.\n"
        "Do not include Markdown fences or explanations.\n"
        "Use this schema:\n"
        '[{"operation":"REPLACE_TEXT","path":"src/example.py","old_text":"exact text","new_text":"exact replacement"},'
        '{"operation":"REPLACE_LINES","path":"src/example.py","start_line":20,"end_line":25,"new_content":"complete replacement lines"},'
        '{"operation":"INSERT_LINES","path":"src/example.py","line_number":10,"content":"code to insert"},'
        '{"operation":"CREATE_FILE","path":"src/example.py","content":"complete file content"}]\n'
        "Preserve Python indentation exactly. Return multiline strings as JSON strings, not escaped shell commands.\n"
        "Only edit the approved project files. Never include secrets or unrelated files.\n\n"
        "Proposed solution:\n"
        f"{state.proposed_changes or ''}"
    )
    try:
        operations_text = llm.chat(
            [{"role": "user", "content": prompt}],
            log_section="4. Generated Edit Operations",
        )
    except Exception as exc:  # noqa: BLE001
        state.execution_status = f"apply_failed: {exc}"
        return state

    project_dir = state.project_directory or str(Path.cwd())

    operations_text = operations_text.strip()
    if operations_text.startswith("```"):
        operations_text = operations_text.strip("`").strip()
        if operations_text.lower().startswith("json"):
            operations_text = operations_text[4:].strip()
        fence_end = operations_text.rfind("```")
        if fence_end >= 0:
            operations_text = operations_text[:fence_end].strip()

    try:
        operations = json.loads(operations_text)
        if not isinstance(operations, list):
            raise ValueError("Edit operations must be a JSON array.")
    except (json.JSONDecodeError, ValueError) as exc:
        state.execution_status = f"apply_error: invalid JSON edit operations: {exc}"
        return state

    for operation in operations:
        if not isinstance(operation, dict):
            continue
        op = str(operation.get("operation", "")).strip().upper()
        path_part = str(operation.get("path", "")).strip()
        try:
            if op == "REPLACE_TEXT":
                result = edit_ops.replace_text(
                    path_part,
                    str(operation.get("old_text", "")),
                    str(operation.get("new_text", "")),
                    base=project_dir,
                )
            elif op == "REPLACE_LINES":
                result = edit_ops.replace_lines(
                    path_part,
                    int(operation.get("start_line", 0)),
                    int(operation.get("end_line", 0)),
                    str(operation.get("new_content", "")),
                    base=project_dir,
                )
            elif op == "INSERT_LINES":
                result = edit_ops.insert_lines(
                    path_part,
                    int(operation.get("line_number", 1)),
                    str(operation.get("content", "")),
                    base=project_dir,
                )
            elif op == "CREATE_FILE":
                result = edit_ops.create_file(
                    path_part,
                    str(operation.get("content", "")),
                    base=project_dir,
                )
            else:
                result = {"success": False, "error": f"Unsupported operation: {op}"}
        except (TypeError, ValueError) as exc:
            result = {"success": False, "error": str(exc)}

        if result.get("success"):
            if path_part and path_part not in state.modified_files:
                state.modified_files.append(path_part)
        else:
            state.execution_status = f"apply_error: {result.get('error')}"

    state.execution_status = "changes_applied"
    return state


def validate_changes(state: AgentState) -> AgentState:
    """Run tests and syntax checks to validate the changes."""
    project_dir = state.project_directory or str(Path.cwd())

    # Syntax check modified files
    for file_path in state.modified_files:
        resolved_path = Path(file_path)
        if not resolved_path.is_absolute():
            resolved_path = Path(project_dir) / resolved_path
        result = terminal.check_source_syntax(resolved_path)
        if not result.get("valid"):
            state.test_results = f"Syntax error in {file_path}: {result.get('error')}"
            state.validation_status = "failed"
            state.execution_status = "validation_failed"
            return state
    
    test_files = [
        path
        for path in Path(project_dir).rglob("*")
        if path.is_file()
        and (
            path.name.startswith("test_")
            or path.name.endswith("_test.py")
        )
    ]
    
    if test_files:
        test_result = terminal.run_tests(project_dir)
        state.test_results = (
            f"STDOUT:\n{test_result.get('stdout', '')}\n"
            f"STDERR:\n{test_result.get('stderr', '')}\n"
            f"Return code: {test_result.get('returncode')}"
        )
        if test_result.get("returncode") == 0:
            state.validation_status = "passed"
            state.execution_status = "validated"
        else:
            state.validation_status = "failed"
            state.execution_status = "validation_failed"
        return state

    run_results: list[str] = []
    for file_path in state.modified_files:
        resolved_path = Path(file_path)
        if not resolved_path.is_absolute():
            resolved_path = Path(project_dir) / resolved_path
        if resolved_path.suffix.lower() != ".py":
            continue
        try:
            command_result = terminal.run_command(
                f'"{Path(__import__("sys").executable)}" "{resolved_path}"',
                working_directory=project_dir,
            )
        except Exception as exc:  # noqa: BLE001
            command_result = {"returncode": -1, "stdout": "", "stderr": str(exc)}
        run_results.append(
            f"Command: python {resolved_path}\n"
            f"STDOUT:\n{command_result.get('stdout', '')}\n"
            f"STDERR:\n{command_result.get('stderr', '')}\n"
            f"Return code: {command_result.get('returncode')}"
        )
        if command_result.get("returncode") != 0:
            state.test_results = "\n\n".join(run_results)
            state.validation_status = "failed"
            state.execution_status = "validation_failed"
            return state

    state.test_results = (
        "\n\n".join(run_results)
        if run_results
        else "No test files found and no executable Python file was modified."
    )
    state.validation_status = "passed"
    state.execution_status = "validated"

    return state


def retry_or_finish(state: AgentState) -> AgentState:
    """Decide whether to retry or finish based on validation and retry count."""
    if state.validation_status == "passed":
        state.execution_status = "completed"
        return "final_report"

    if state.retry_count >= state.max_retries:
        state.execution_status = "max_retries_reached"
        return "final_report"

    state.retry_count += 1
    state.execution_status = f"retry_{state.retry_count}"
    return "propose_solution"


def final_report(state: AgentState) -> AgentState:
    """Provide a concise final report."""
    print("\n" + "=" * 60)
    print("FINAL REPORT")
    print("=" * 60)
    print(f"Original problem: {state.user_request}")
    print(f"Root cause: {state.root_cause or 'N/A'}")
    print(f"Files modified: {', '.join(state.modified_files) if state.modified_files else 'None'}")
    print(f"Proposed changes: {state.proposed_changes or 'N/A'}")
    print(f"Test results: {state.test_results or 'N/A'}")
    print(f"Validation status: {state.validation_status}")
    print(f"Execution status: {state.execution_status}")
    print(f"Retry count: {state.retry_count}/{state.max_retries}")
    print("=" * 60 + "\n")
    return state
