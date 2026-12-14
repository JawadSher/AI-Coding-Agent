"""Project discovery: languages, frameworks, package managers, commands, Git.

The profile produced here is compact, deterministic, and safe to inject into an
LLM prompt. Discovery never executes project code; the only subprocess is a
read-only ``git status`` query.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from ..tools import file_ops, project as project_tools

CONFIG_FILES = (
    "requirements.txt",
    "requirements-dev.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "Pipfile",
    "poetry.lock",
    "uv.lock",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lockb",
    "tsconfig.json",
    "go.mod",
    "Cargo.toml",
    "Gemfile",
    "composer.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Makefile",
    "CMakeLists.txt",
    ".python-version",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
)

LANGUAGE_BY_EXTENSION: dict[str, str] = {
    ".py": "Python",
    ".pyw": "Python",
    ".pyi": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".c": "C",
    ".h": "C/C++",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".swift": "Swift",
    ".scala": "Scala",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".sql": "SQL",
    ".vue": "Vue",
    ".svelte": "Svelte",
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

_IMPORTANT_DIR_CANDIDATES = (
    "src",
    "app",
    "lib",
    "pkg",
    "packages",
    "cmd",
    "internal",
    "backend",
    "frontend",
    "api",
    "tests",
    "test",
    "scripts",
    "docs",
)

_MAX_SCAN_FILES = 3000


def _is_skipped_dir(name: str) -> bool:
    return name in _SKIP_DIRS or name.startswith(".")


def _iter_project_files(root: Path, max_files: int = _MAX_SCAN_FILES):
    """Yield project files while skipping dependency/build/hidden directories."""
    seen = 0
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not _is_skipped_dir(d))
        for name in sorted(files):
            if name.endswith(".coding-agent.bak"):
                continue
            seen += 1
            if seen > max_files:
                return
            yield Path(current) / name


def detect_languages(root: str | Path, max_files: int = _MAX_SCAN_FILES) -> list[str]:
    """Detect programming languages by source file extension frequency."""
    root_path = Path(root)
    counts: Counter[str] = Counter()
    for file_path in _iter_project_files(root_path, max_files=max_files):
        language = LANGUAGE_BY_EXTENSION.get(file_path.suffix.lower())
        if language:
            counts[language] += 1
    return [language for language, _count in counts.most_common()]


def _read_config_files(root: Path) -> dict[str, str]:
    configs: dict[str, str] = {}
    for name in CONFIG_FILES:
        result = file_ops.read_file(name, base=root)
        if not result.get("error") and result.get("content") is not None:
            content = str(result.get("content", "")).strip()
            if content:
                configs[name] = content[:4000]
    return configs


def _package_json(root: Path) -> dict[str, Any]:
    try:
        data = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except OSError, ValueError, UnicodeDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def detect_package_managers(
    root: str | Path, config_files: dict[str, str] | None = None
) -> list[str]:
    """Detect package managers from lockfiles and manifest contents."""
    root_path = Path(root)
    configs = (
        config_files if config_files is not None else _read_config_files(root_path)
    )
    managers: list[str] = []

    def add(name: str) -> None:
        if name not in managers:
            managers.append(name)

    pyproject = configs.get("pyproject.toml", "")
    if (root_path / "uv.lock").is_file() or "[tool.uv" in pyproject:
        add("uv")
    if "[tool.poetry]" in pyproject or "poetry.lock" in configs:
        add("poetry")
    if "Pipfile" in configs:
        add("pipenv")
    if (
        "requirements.txt" in configs
        or "requirements-dev.txt" in configs
        or "setup.py" in configs
    ) and not any(m in managers for m in ("uv", "poetry", "pipenv")):
        add("pip")
    if "pyproject.toml" in configs and not any(
        manager in managers for manager in ("uv", "poetry", "pipenv", "pip")
    ):
        add("pip")

    if "package.json" in configs:
        if (root_path / "pnpm-lock.yaml").is_file():
            add("pnpm")
        elif (root_path / "yarn.lock").is_file():
            add("yarn")
        elif (root_path / "bun.lockb").is_file():
            add("bun")
        else:
            add("npm")
    if "Cargo.toml" in configs:
        add("cargo")
    if "go.mod" in configs:
        add("go")
    if "Gemfile" in configs:
        add("bundler")
    if "composer.json" in configs:
        add("composer")
    if "pom.xml" in configs:
        add("maven")
    if "build.gradle" in configs or "build.gradle.kts" in configs:
        add("gradle")
    return managers


def detect_frameworks(
    root: str | Path, config_files: dict[str, str] | None = None
) -> list[str]:
    """Detect common frameworks/libraries from manifests and known files."""
    root_path = Path(root)
    configs = (
        config_files if config_files is not None else _read_config_files(root_path)
    )
    text = "\n".join(configs.values()).lower()
    frameworks: list[str] = []

    def add(name: str, *needles: str) -> None:
        if name not in frameworks and any(needle in text for needle in needles):
            frameworks.append(name)

    add("Django", "django")
    add("Flask", "flask")
    add("FastAPI", "fastapi")
    add("LangGraph", "langgraph")
    add("LangChain", "langchain")
    add("SQLAlchemy", "sqlalchemy")
    add("Pytest", "pytest")
    add("Streamlit", "streamlit")
    add("React", '"react"', "react-dom")
    add("Next.js", '"next"', "next.js")
    add("Vue", '"vue"')
    add("Svelte", '"svelte"', "sveltejs")
    add("Angular", '"@angular/core"')
    add("Express", '"express"')
    add("NestJS", '"@nestjs/')
    add("Vite", '"vite"')
    add("Jest", '"jest"')
    add("Vitest", '"vitest"')
    add("Tailwind CSS", "tailwind")
    add("Rails", "rails")
    add("Laravel", "laravel")
    add("Spring", "spring-boot")
    add("Tauri", '"@tauri-apps/')
    add("Electron", '"electron"')

    marker_files = {
        "manage.py": "Django",
        "next.config.js": "Next.js",
        "next.config.mjs": "Next.js",
        "vite.config.ts": "Vite",
        "vite.config.js": "Vite",
        "angular.json": "Angular",
    }
    for filename, framework in marker_files.items():
        if (root_path / filename).is_file() and framework not in frameworks:
            frameworks.append(framework)
    return frameworks


def detect_important_directories(root: str | Path) -> list[str]:
    """List likely source/test/documentation directories relative to root."""
    root_path = Path(root)
    directories: list[str] = []
    for name in _IMPORTANT_DIR_CANDIDATES:
        candidate = root_path / name
        if candidate.is_dir() and name not in directories:
            directories.append(name)
    # Add any other top-level directory containing source files.
    try:
        for entry in sorted(root_path.iterdir()):
            if (
                entry.is_dir()
                and not _is_skipped_dir(entry.name)
                and entry.name not in directories
            ):
                for child in entry.rglob("*"):
                    if (
                        child.is_file()
                        and child.suffix.lower() in LANGUAGE_BY_EXTENSION
                    ):
                        directories.append(entry.name)
                        break
    except OSError:
        pass
    return directories


def _node_scripts(root: Path) -> dict[str, str]:
    package = _package_json(root)
    scripts = package.get("scripts")
    if not isinstance(scripts, dict):
        return {}
    return {str(key): str(value) for key, value in scripts.items() if value}


def detect_test_and_build_commands(
    root: str | Path,
    languages: list[str],
    package_managers: list[str],
    config_files: dict[str, str] | None = None,
) -> dict[str, list[str]]:
    """Infer likely test and build commands without executing them."""
    root_path = Path(root)
    configs = (
        config_files if config_files is not None else _read_config_files(root_path)
    )
    test_commands: list[str] = []
    build_commands: list[str] = []

    def add(target: list[str], command: str) -> None:
        if command and command not in target:
            target.append(command)

    tests_dir = any(
        (root_path / name).is_dir() for name in ("tests", "test", "__tests__")
    )
    pyproject = configs.get("pyproject.toml", "").lower()
    has_pytest = "pytest" in "\n".join(configs.values()).lower()

    if "Python" in languages or any(
        name in configs
        for name in ("pyproject.toml", "requirements.txt", "setup.py", "Pipfile")
    ):
        if "uv" in package_managers:
            if has_pytest or "[tool.pytest" in pyproject:
                add(test_commands, "uv run python -m pytest -q")
            if tests_dir:
                add(test_commands, "uv run python -m unittest discover -s tests")
            if not test_commands:
                add(test_commands, "uv run python -m pytest -q")
            if "pyproject.toml" in configs:
                add(build_commands, "uv build")
        elif "poetry" in package_managers:
            add(test_commands, "poetry run pytest -q")
            if tests_dir:
                add(test_commands, "poetry run python -m unittest discover -s tests")
            if "pyproject.toml" in configs:
                add(build_commands, "poetry build")
        else:
            if has_pytest or "[tool.pytest" in pyproject:
                add(test_commands, "python -m pytest -q")
            if tests_dir:
                add(test_commands, "python -m unittest discover -s tests")
            if not test_commands:
                add(test_commands, "python -m pytest -q")
            if "pyproject.toml" in configs or "setup.py" in configs:
                add(build_commands, "python -m build")

    if "package.json" in configs:
        scripts = _node_scripts(root_path)
        if "pnpm" in package_managers:
            runner = "pnpm"
        elif "yarn" in package_managers:
            runner = "yarn"
        elif "bun" in package_managers:
            runner = "bun"
        else:
            runner = "npm"
        if "test" in scripts:
            add(test_commands, f"{runner} test")
        if "build" in scripts:
            add(build_commands, f"{runner} run build")
        if not test_commands and any(
            key in scripts for key in ("test:unit", "test:e2e")
        ):
            add(test_commands, f"{runner} test")
        if not test_commands and configs.get("tsconfig.json"):
            add(test_commands, f"{runner} test")

    if "Cargo.toml" in configs:
        add(test_commands, "cargo test")
        add(build_commands, "cargo build")
    if "go.mod" in configs:
        add(test_commands, "go test ./...")
        add(build_commands, "go build ./...")
    if "Gemfile" in configs:
        add(test_commands, "bundle exec rspec")
        if not (root_path / "spec").is_dir():
            add(test_commands, "bundle exec rake test")
    if "pom.xml" in configs:
        add(test_commands, "mvn test")
        add(build_commands, "mvn package -DskipTests")
    if "build.gradle" in configs or "build.gradle.kts" in configs:
        add(test_commands, "./gradlew test")
        add(build_commands, "./gradlew build")

    return {"test_commands": test_commands, "build_commands": build_commands}


def get_git_status(project_dir: str | Path, *, timeout: int = 5) -> dict[str, Any]:
    """Return read-only Git status when the directory is a Git work tree."""
    root = Path(project_dir)
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "status", "--short", "--branch"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "available": False,
            "branch": None,
            "changes": [],
            "summary": f"Git status unavailable: {exc}",
        }

    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        message = detail[0] if detail else "not a Git repository"
        return {
            "available": False,
            "branch": None,
            "changes": [],
            "summary": f"Git status unavailable: {message[:200]}",
        }

    lines = [line.rstrip() for line in result.stdout.splitlines() if line.strip()]
    branch: str | None = None
    changes: list[str] = []
    for line in lines:
        if line.startswith("##"):
            branch = line[2:].strip() or None
        else:
            changes.append(line.strip())

    if branch:
        branch_name = branch.split("...")[0].split(" ")[0].strip()
        if branch_name:
            branch = branch_name
    summary = f"On branch {branch or 'unknown'}"
    if changes:
        summary += f", {len(changes)} changed file(s): " + ", ".join(changes[:10])
        if len(changes) > 10:
            summary += f" (+{len(changes) - 10} more)"
    else:
        summary += ", working tree clean"
    return {
        "available": True,
        "branch": branch,
        "changes": changes,
        "summary": summary,
    }


def discover_project(
    project_dir: str | Path,
    *,
    current_file: str | None = None,
    max_depth: int = 3,
) -> dict[str, Any]:
    """Build the compact project profile used by context assembly."""
    root = Path(project_dir)
    try:
        root = root.resolve()
    except OSError:
        pass

    configs = _read_config_files(root)
    structure = project_tools.get_project_structure(root, max_depth=max_depth)
    languages = detect_languages(root)
    # Manifest languages contribute even when no source files were scanned.
    manifest_languages = {
        "pyproject.toml": "Python",
        "requirements.txt": "Python",
        "setup.py": "Python",
        "Pipfile": "Python",
        "package.json": "JavaScript",
        "tsconfig.json": "TypeScript",
        "Cargo.toml": "Rust",
        "go.mod": "Go",
        "Gemfile": "Ruby",
        "composer.json": "PHP",
        "pom.xml": "Java",
        "build.gradle": "Java",
        "build.gradle.kts": "Kotlin",
    }
    for manifest, language in manifest_languages.items():
        if manifest in configs and language not in languages:
            languages.append(language)

    package_managers = detect_package_managers(root, configs)
    frameworks = detect_frameworks(root, configs)
    commands = detect_test_and_build_commands(
        root, languages, package_managers, configs
    )
    git = get_git_status(root)
    profile: dict[str, Any] = {
        "root": str(root),
        "current_file": str(current_file) if current_file else None,
        "languages": languages,
        "frameworks": frameworks,
        "package_managers": package_managers,
        "config_files": configs,
        "structure": structure.get("structure", {}),
        "structure_error": structure.get("error"),
        "important_directories": detect_important_directories(root),
        "test_commands": commands["test_commands"],
        "build_commands": commands["build_commands"],
        "git_status": git,
    }
    profile["summary"] = format_project_profile(profile)
    return profile


def format_project_profile(profile: dict[str, Any]) -> str:
    """Render a compact human/LLM-readable project discovery summary."""
    if not profile:
        return ""
    lines: list[str] = []
    root = profile.get("root")
    if root:
        lines.append(f"Project root: {root}")
    languages = profile.get("languages") or []
    if languages:
        lines.append("Languages: " + ", ".join(str(item) for item in languages))
    frameworks = profile.get("frameworks") or []
    if frameworks:
        lines.append("Frameworks: " + ", ".join(str(item) for item in frameworks))
    managers = profile.get("package_managers") or []
    if managers:
        lines.append("Package managers: " + ", ".join(str(item) for item in managers))
    important = profile.get("important_directories") or []
    if important:
        lines.append("Important directories: " + ", ".join(str(i) for i in important))
    test_commands = profile.get("test_commands") or []
    if test_commands:
        lines.append("Likely test commands: " + ", ".join(test_commands))
    build_commands = profile.get("build_commands") or []
    if build_commands:
        lines.append("Likely build commands: " + ", ".join(build_commands))
    git = profile.get("git_status")
    if isinstance(git, dict) and git.get("summary"):
        lines.append(f"Git: {git['summary']}")
    return "\n".join(lines)
