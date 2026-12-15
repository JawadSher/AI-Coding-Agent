"""Terminal and testing tools."""

from __future__ import annotations

import subprocess
import importlib.util
from pathlib import Path
from typing import Any

from .formatting import detect_language, validate_syntax
from .path_utils import resolve_project_path
from .text_io import read_text_file


def run_command(
    command: str,
    working_directory: str | Path | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Run a shell command and capture its output.

    Returns a dict with 'stdout', 'stderr', 'returncode', and 'error'.
    """
    try:
        cwd = str(Path(working_directory).resolve()) if working_directory else None
        result = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode,
            "error": None,
        }
    except subprocess.TimeoutExpired:
        return {
            "stdout": "",
            "stderr": f"Command timed out after {timeout} seconds.",
            "returncode": -1,
            "error": "timeout",
        }
    except Exception as exc:  # noqa: BLE001
        return {"stdout": "", "stderr": "", "returncode": -1, "error": str(exc)}


def run_tests(working_directory: str | Path | None = None) -> dict[str, Any]:
    """Run the available test runner in the working directory."""
    if importlib.util.find_spec("pytest") is not None:
        return run_command("python -m pytest -q", working_directory)

    tests_directory = Path(working_directory or Path.cwd()) / "tests"
    if tests_directory.is_dir():
        return run_command(
            "python -m unittest discover -s tests -v",
            working_directory,
        )

    return {
        "stdout": "",
        "stderr": "No pytest or unittest test suite is available.",
        "returncode": None,
        "error": "Test runner unavailable",
    }


def check_python_syntax(
    path: str | Path, base: str | Path | None = None
) -> dict[str, Any]:
    """Check Python syntax of a file by compiling it."""
    try:
        if base is not None:
            file_path, error = resolve_project_path(path, base)
            if error or file_path is None:
                return {"valid": False, "error": error}
        else:
            file_path = Path(path)
        if not file_path.exists():
            return {"valid": False, "error": f"File does not exist: {file_path}"}
        if not file_path.is_file():
            return {"valid": False, "error": f"Not a file: {file_path}"}

        source = read_text_file(file_path).text
        compile(source, str(file_path), "exec")
        return {"valid": True, "error": None}
    except SyntaxError as exc:
        return {
            "valid": False,
            "error": f"Syntax error at line {exc.lineno}: {exc.msg}",
        }
    except Exception as exc:  # noqa: BLE001
        return {"valid": False, "error": str(exc)}


def check_source_syntax(
    path: str | Path, base: str | Path | None = None
) -> dict[str, Any]:
    """Check syntax for supported source languages."""
    if base is not None:
        file_path, error = resolve_project_path(path, base)
        if error or file_path is None:
            return {"valid": False, "error": error}
    else:
        file_path = Path(path)
    if not file_path.exists():
        return {"valid": False, "error": f"File does not exist: {file_path}"}

    language = detect_language(file_path)
    if language == "python":
        return check_python_syntax(file_path)

    try:
        content = read_text_file(file_path).text
    except Exception as exc:  # noqa: BLE001
        return {"valid": False, "error": str(exc)}
    return validate_syntax(file_path, content)
