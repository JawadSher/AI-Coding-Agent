"""Language detection, formatting, and syntax validation."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .path_utils import resolve_project_path
from .text_io import read_text_file


def _resolve_format_path(
    path: str | Path, base: str | Path | None
) -> tuple[Path | None, str | None]:
    if base is None:
        return Path(path), None
    resolved, error = resolve_project_path(path, base)
    return resolved, error


def detect_language(path: str | Path, base: str | Path | None = None) -> str:
    """Detect a source language from its file extension or shebang."""
    file_path, _error = _resolve_format_path(path, base)
    if file_path is None:
        return "unknown"
    suffix = file_path.suffix.lower()
    extension_map = {
        ".py": "python",
        ".pyw": "python",
        ".pyi": "python",
        ".js": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".java": "java",
        ".c": "c",
        ".h": "c",
        ".cpp": "cpp",
        ".cc": "cpp",
        ".cxx": "cpp",
        ".hpp": "cpp",
        ".hh": "cpp",
        ".cs": "csharp",
        ".go": "go",
        ".rs": "rust",
        ".rb": "ruby",
        ".php": "php",
        ".swift": "swift",
        ".kt": "kotlin",
    }
    if suffix in extension_map:
        return extension_map[suffix]

    try:
        first_line = read_text_file(file_path).text.splitlines()[:1]
    except OSError, UnicodeDecodeError, ValueError:
        first_line = []
    if first_line:
        shebang = first_line[0].lower()
        if "python" in shebang:
            return "python"
    return "unknown"


def validate_syntax(
    path: str | Path, content: str, base: str | Path | None = None
) -> dict[str, Any]:
    """Validate syntax for supported languages before content is written."""
    file_path, error = _resolve_format_path(path, base)
    if error or file_path is None:
        return {"valid": False, "error": error}
    language = detect_language(file_path)

    if language == "python":
        try:
            compile(content, str(file_path), "exec")
        except SyntaxError as exc:
            line = exc.lineno or 0
            return {
                "valid": False,
                "error": f"Python syntax error at line {line}: {exc.msg}",
            }
        except Exception as exc:  # noqa: BLE001
            return {"valid": False, "error": str(exc)}
        return {"valid": True, "error": None}

    if language in {"c", "cpp"}:
        compiler = shutil.which("g++" if language == "cpp" else "gcc")
        if not compiler:
            return {
                "valid": None,
                "error": "No C/C++ compiler found for syntax validation.",
            }

        suffix = file_path.suffix or (".cpp" if language == "cpp" else ".c")
        temp_path = file_path.with_name(f".coding-agent-{file_path.name}{suffix}")
        try:
            temp_path.write_text(content, encoding="utf-8")
            result = subprocess.run(
                [compiler, "-fsyntax-only", str(temp_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                return {"valid": False, "error": result.stderr.strip()}
            return {"valid": True, "error": None}
        except Exception as exc:  # noqa: BLE001
            return {"valid": False, "error": str(exc)}
        finally:
            temp_path.unlink(missing_ok=True)

    return {"valid": None, "error": None}


def format_document(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
    """Format a document using a language-specific formatter."""
    file_path, error = _resolve_format_path(path, base)
    if error or file_path is None:
        return {"success": False, "error": error}
    if not file_path.is_file():
        return {"success": False, "error": f"File does not exist: {file_path}"}

    language = detect_language(file_path)
    if language == "python":
        try:
            result = subprocess.run(
                [sys.executable, "-m", "black", "--quiet", str(file_path)],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except Exception as exc:  # noqa: BLE001
            return {"success": False, "error": str(exc)}
        if result.returncode != 0:
            return {"success": False, "error": result.stderr.strip()}
        return {"success": True, "language": language, "error": None}

    if language in {"c", "cpp"}:
        clang_format = shutil.which("clang-format")
        if not clang_format:
            return {
                "success": False,
                "language": language,
                "error": "clang-format is not installed.",
            }
        try:
            result = subprocess.run(
                [clang_format, "-i", str(file_path)],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except Exception as exc:  # noqa: BLE001
            return {"success": False, "language": language, "error": str(exc)}
        if result.returncode != 0:
            return {
                "success": False,
                "language": language,
                "error": result.stderr.strip(),
            }
        return {"success": True, "language": language, "error": None}

    return {"success": True, "language": language, "error": None}
