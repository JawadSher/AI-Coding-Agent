"""Relevant-code retrieval for context assembly.

Instead of dumping a project into the prompt, this module searches source files
for symbols mentioned by the user, returns small code sections around matches,
and reports the imports/local dependencies needed to understand them.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

SOURCE_EXTENSIONS = {
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".kts",
    ".c",
    ".h",
    ".cpp",
    ".cc",
    ".cxx",
    ".hpp",
    ".cs",
    ".rb",
    ".php",
    ".swift",
    ".scala",
    ".vue",
    ".svelte",
}

_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "dist",
    "build",
    "target",
    "out",
    "bin",
    "obj",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".idea",
    ".vscode",
    "coverage",
    ".next",
    ".nuxt",
    "vendor",
}

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "bug",
    "bugs",
    "by",
    "can",
    "check",
    "code",
    "content",
    "create",
    "do",
    "error",
    "file",
    "files",
    "file",
    "fix",
    "folder",
    "for",
    "from",
    "function",
    "get",
    "in",
    "into",
    "is",
    "it",
    "json",
    "lib",
    "make",
    "md",
    "modify",
    "need",
    "new",
    "of",
    "old",
    "on",
    "or",
    "path",
    "please",
    "py",
    "read",
    "remove",
    "run",
    "set",
    "should",
    "show",
    "src",
    "test",
    "tests",
    "that",
    "the",
    "then",
    "this",
    "to",
    "txt",
    "update",
    "use",
    "with",
    "your",
}

_IDENTIFIER_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
_PATH_RE = re.compile(r"[\w./\\-]+\.[A-Za-z0-9]{1,10}")
_BACKTICK_RE = re.compile(r"`([^`]+)`")
_PY_DEF_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_JS_DEF_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class)\s+([A-Za-z_$][\w$]*)"
)
_IMPORT_RE = re.compile(
    r"^\s*(?:from\s+[.\w]+\s+import\b|import\s+[.\w]|import\s+['\"]|"
    r"const\s+.*=\s*require\(|.*\bfrom\s+['\"])"
)
_PY_FROM_IMPORT_RE = re.compile(r"^\s*from\s+([.\w]+)\s+import\b")
_PY_IMPORT_RE = re.compile(r"^\s*import\s+([\w.]+)")
_JS_RELATIVE_IMPORT_RE = re.compile(r"(?:from\s+|require\()\s*['\"](\.[^'\"]+)['\"]")

_MAX_FILE_BYTES = 512_000
_MAX_SCAN_FILES = 1500


def _is_skipped_dir(name: str) -> bool:
    return name in _SKIP_DIRS or name.startswith(".")


def _iter_source_files(root: Path, max_files: int = _MAX_SCAN_FILES):
    seen = 0
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not _is_skipped_dir(d))
        for name in sorted(files):
            path = Path(current) / name
            if path.suffix.lower() not in SOURCE_EXTENSIONS:
                continue
            if name.endswith(".coding-agent.bak"):
                continue
            try:
                if path.stat().st_size > _MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            seen += 1
            if seen > max_files:
                return
            yield path


def _ordered_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def extract_query_symbols(query: str) -> list[str]:
    """Extract likely symbols/paths from a natural-language request."""
    text = query or ""
    symbols: list[str] = []

    for block in _BACKTICK_RE.findall(text):
        for token in _IDENTIFIER_RE.findall(block) + _PATH_RE.findall(block):
            symbols.append(token)

    symbols.extend(_PATH_RE.findall(text))

    for token in _IDENTIFIER_RE.findall(text):
        lowered = token.lower()
        if lowered in _STOPWORDS or len(token) < 3:
            continue
        # Keep code-shaped identifiers and distinctive words such as
        # "calculator" or "add" so requests without backticks still retrieve
        # relevant definitions.
        symbols.append(token)

    return _ordered_unique(symbols)[:24]


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except OSError, UnicodeDecodeError:
        return []


def _imports(lines: list[str], max_imports: int = 20) -> list[str]:
    imports: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if _IMPORT_RE.match(line):
            imports.append(stripped)
            if len(imports) >= max_imports:
                break
    return imports


def _definition_name(line: str) -> str | None:
    match = _PY_DEF_RE.match(line)
    if match:
        return match.group(1)
    match = _JS_DEF_RE.match(line)
    return match.group(1) if match else None


def _definition_range(lines: list[str], index: int, max_lines: int = 40) -> int:
    """Return an exclusive end line for a Python-style definition block."""
    stripped = lines[index].lstrip()
    if not (
        stripped.startswith("def ")
        or stripped.startswith("async def ")
        or stripped.startswith("class ")
    ):
        return min(len(lines), index + 1)
    indent = len(lines[index]) - len(stripped)
    end = index + 1
    while end < len(lines) and end - index < max_lines:
        line = lines[end]
        if not line.strip():
            end += 1
            continue
        current_indent = len(line) - len(line.lstrip())
        if current_indent <= indent:
            break
        end += 1
    return end


def _snippets_for_symbol(
    lines: list[str],
    symbol: str,
    *,
    context_lines: int = 3,
    max_matches: int = 2,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    snippets: list[dict[str, Any]] = []
    definitions: list[str] = []
    score = 0
    lower_symbol = symbol.lower()
    identifier = re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", symbol)
    pattern = (
        re.compile(rf"\b{re.escape(symbol)}\b", re.IGNORECASE) if identifier else None
    )
    for index, line in enumerate(lines):
        if pattern is not None:
            if not pattern.search(line):
                continue
        elif lower_symbol not in line.lower():
            continue
        name = _definition_name(line)
        if name and name == symbol:
            score += 5
            definitions.append(line.strip())
        else:
            score += 1
        if len(snippets) >= max_matches:
            continue
        start = max(0, index - context_lines)
        definition_end = _definition_range(lines, index)
        end = max(index + context_lines + 1, definition_end)
        end = min(len(lines), end)
        if snippets and start <= snippets[-1]["end_line"]:
            snippets[-1]["end_line"] = max(snippets[-1]["end_line"], end)
            snippets[-1]["content"] = "\n".join(lines[start:end])
            continue
        snippets.append(
            {
                "start_line": start + 1,
                "end_line": end,
                "content": "\n".join(lines[start:end]),
            }
        )
    return snippets, score, definitions


def _resolve_python_import(
    root: Path, source_file: Path, module: str, imported_name: str | None = None
) -> list[Path]:
    candidates: list[Path] = []
    if module.startswith("."):
        dots = len(module) - len(module.lstrip("."))
        base = source_file.parent
        for _ in range(max(0, dots - 1)):
            base = base.parent
        relative = module[dots:].replace(".", os.sep)
        if relative:
            candidates.extend(
                [base / relative / "__init__.py", base / (relative + ".py")]
            )
        else:
            candidates.append(base / "__init__.py")
    else:
        relative = module.replace(".", os.sep)
        for prefix in (root, root / "src"):
            candidates.extend(
                [prefix / relative / "__init__.py", prefix / (relative + ".py")]
            )

    if imported_name:
        for candidate in list(candidates):
            if candidate.name == "__init__.py":
                candidates.append(candidate.parent / (imported_name + ".py"))

    resolved: list[Path] = []
    for candidate in candidates:
        if candidate.is_file() and candidate not in resolved:
            resolved.append(candidate)
    return resolved


def _resolve_js_import(root: Path, source_file: Path, specifier: str) -> list[Path]:
    base = source_file.parent / specifier
    candidates = [base]
    for suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte"):
        candidates.append(Path(str(base) + suffix))
    candidates.extend(
        [
            base / "index.js",
            base / "index.ts",
            base / "index.tsx",
        ]
    )
    resolved: list[Path] = []
    for candidate in candidates:
        try:
            candidate = candidate.resolve()
        except OSError:
            continue
        try:
            candidate.relative_to(root.resolve())
        except ValueError:
            continue
        if candidate.is_file() and candidate not in resolved:
            resolved.append(candidate)
    return resolved


def _local_imports(root: Path, source_file: Path, lines: list[str]) -> list[Path]:
    found: list[Path] = []
    for line in lines:
        match = _PY_FROM_IMPORT_RE.match(line)
        if match:
            module = match.group(1)
            imported = None
            remainder = line[match.end() :].strip()
            if remainder and not remainder.startswith("("):
                imported = remainder.split(",")[0].strip().split()[0]
            for candidate in _resolve_python_import(
                root, source_file, module, imported
            ):
                if candidate not in found:
                    found.append(candidate)
            continue
        match = _PY_IMPORT_RE.match(line)
        if match:
            for module in match.group(1).split(","):
                for candidate in _resolve_python_import(
                    root, source_file, module.strip()
                ):
                    if candidate not in found:
                        found.append(candidate)
            continue
        match = _JS_RELATIVE_IMPORT_RE.search(line)
        if match:
            for candidate in _resolve_js_import(root, source_file, match.group(1)):
                if candidate not in found:
                    found.append(candidate)
    return found


def _merge_snippets(
    snippets: list[dict[str, Any]], lines: list[str]
) -> list[dict[str, Any]]:
    """Merge overlapping line ranges produced for multiple symbols."""
    if not snippets:
        return []
    ordered = sorted(snippets, key=lambda item: item["start_line"])
    merged: list[dict[str, Any]] = []
    for snippet in ordered:
        if merged and snippet["start_line"] <= merged[-1]["end_line"]:
            merged[-1]["end_line"] = max(merged[-1]["end_line"], snippet["end_line"])
            start = merged[-1]["start_line"] - 1
            end = merged[-1]["end_line"]
            merged[-1]["content"] = "\n".join(lines[start:end])
        else:
            merged.append(dict(snippet))
    return merged


def _relative_path(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except OSError, ValueError:
        return str(path)


def _public_snippets(
    snippets: list[dict[str, Any]], max_chars: int
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    used = 0
    for snippet in snippets:
        content = str(snippet.get("content", ""))
        remaining = max_chars - used
        if remaining <= 0:
            break
        if len(content) > remaining:
            content = content[:remaining].rstrip() + "\n... [truncated]"
        result.append({**snippet, "content": content})
        used += len(content)
        if content.endswith("[truncated]"):
            break
    return result


def retrieve_relevant_code(
    project_dir: str | Path,
    query: str,
    *,
    current_file: str | None = None,
    max_files: int = 5,
    max_chars_per_file: int = 6000,
    include_imports: int = 2,
) -> list[dict[str, Any]]:
    """Retrieve small, relevant code sections for symbols in ``query``."""
    try:
        root = Path(project_dir).resolve()
    except OSError:
        return []
    if not root.is_dir():
        return []

    symbols = extract_query_symbols(query)
    if not symbols:
        return []

    normalized_query = (query or "").lower()
    current_path: Path | None = None
    if current_file:
        candidate = Path(current_file)
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            current_path = candidate.resolve()
        except OSError:
            current_path = None

    ranked: list[
        tuple[int, Path, list[str], list[str], list[dict[str, Any]], list[str]]
    ] = []
    for file_path in _iter_source_files(root):
        lines = _read_lines(file_path)
        if not lines:
            continue
        relative = _relative_path(root, file_path)
        file_score = 0
        matched: list[str] = []
        all_snippets: list[dict[str, Any]] = []
        definitions: list[str] = []
        lower_relative = relative.lower()
        for symbol in symbols:
            if symbol.lower() in lower_relative:
                file_score += 6
            snippets, score, found_definitions = _snippets_for_symbol(lines, symbol)
            if score:
                file_score += score
                if symbol not in matched:
                    matched.append(symbol)
                all_snippets.extend(snippets)
                for definition in found_definitions:
                    if definition not in definitions:
                        definitions.append(definition)
        if current_path is not None and file_path.resolve() == current_path:
            file_score += 2
        if file_score <= 0:
            continue
        if not all_snippets:
            all_snippets = [
                {
                    "start_line": 1,
                    "end_line": min(len(lines), 40),
                    "content": "\n".join(lines[:40]),
                }
            ]
        # Deduplicate/merge overlapping line ranges.
        all_snippets = _merge_snippets(all_snippets, lines)
        ranked.append(
            (
                file_score,
                file_path,
                matched,
                _imports(lines),
                all_snippets,
                definitions,
            )
        )

    ranked.sort(key=lambda item: (-item[0], str(item[1])))
    selected = ranked[:max_files]
    results: list[dict[str, Any]] = []
    selected_paths: set[Path] = set()
    for score, file_path, matched, imports, snippets, definitions in selected:
        selected_paths.add(file_path.resolve())
        reason = "matches requested symbol(s): " + ", ".join(matched)
        if current_path is not None and file_path.resolve() == current_path:
            reason += "; current target file"
        results.append(
            {
                "path": _relative_path(root, file_path),
                "score": score,
                "symbols": matched,
                "definitions": definitions,
                "imports": imports,
                "snippets": _public_snippets(snippets, max_chars_per_file),
                "reason": reason,
            }
        )

    # Include a small number of local dependencies so imports can be followed
    # without reading the whole project.
    if include_imports > 0:
        related: list[dict[str, Any]] = []
        for result in list(results):
            source = root / str(result["path"])
            lines = _read_lines(source)
            for imported in _local_imports(root, source, lines):
                resolved = imported.resolve()
                if resolved in selected_paths or len(related) >= include_imports:
                    continue
                imported_lines = _read_lines(imported)
                if not imported_lines:
                    continue
                selected_paths.add(resolved)
                definitions = [
                    line.strip() for line in imported_lines if _definition_name(line)
                ][:8]
                related.append(
                    {
                        "path": _relative_path(root, imported),
                        "score": 0,
                        "symbols": [],
                        "definitions": definitions,
                        "imports": _imports(imported_lines),
                        "snippets": _public_snippets(
                            [
                                {
                                    "start_line": 1,
                                    "end_line": min(len(imported_lines), 30),
                                    "content": "\n".join(imported_lines[:30]),
                                }
                            ],
                            max_chars_per_file,
                        ),
                        "reason": f"local dependency imported by {result['path']}",
                    }
                )
                if len(related) >= include_imports:
                    break
        results.extend(related)

    return results


def format_retrieved_code(results: list[dict[str, Any]]) -> str:
    """Render retrieval results as a compact context section body."""
    if not results:
        return ""
    blocks: list[str] = []
    for result in results:
        header = f"### {result.get('path')} ({result.get('reason', 'relevant')})"
        parts = [header]
        imports = result.get("imports") or []
        if imports:
            parts.append("Imports:\n" + "\n".join(f"- {item}" for item in imports[:10]))
        for snippet in result.get("snippets") or []:
            start = snippet.get("start_line", "?")
            end = snippet.get("end_line", "?")
            parts.append(
                f"Lines {start}-{end}:\n```text\n{snippet.get('content', '')}\n```"
            )
        blocks.append("\n".join(parts))
    return "\n\n".join(blocks)
