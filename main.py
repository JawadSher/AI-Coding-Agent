"""CLI entry point for the AI coding agent."""

from __future__ import annotations

import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent
src_directory = project_root / "src"
if str(src_directory) not in sys.path:
    sys.path.insert(0, str(src_directory))

from coding_agent.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
