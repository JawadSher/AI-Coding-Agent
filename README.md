<div align="center">

# AI Coding Agent

**A terminal-first AI software engineer powered by Python, LangGraph, Groq, and Tavily**

[![Python](https://img.shields.io/badge/Python-3.14+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agent_Workflow-1C3C3C)](https://langchain-ai.github.io/langgraph/)
[![Groq](https://img.shields.io/badge/Groq-openai%2Fgpt--oss--120b-F55036)](https://groq.com/)
[![Tavily](https://img.shields.io/badge/Tavily-Web_Research-4A90E2)](https://tavily.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Black](https://img.shields.io/badge/Code%20Style-Black-000000.svg)](https://black.readthedocs.io/)

Analyze codebases, investigate errors, propose targeted fixes, apply approved changes, and validate results—all from your terminal.

</div>

---

## Overview

**AI Coding Agent** is an interactive, tool-using coding assistant built with LangGraph. It accepts a project directory, source file, traceback, or natural-language bug request, then follows a controlled investigation workflow:

1. Classifies the developer's request.
2. Inspects only the relevant project files and configuration.
3. Traces reported errors and searches for root causes.
4. Reads the complete target file, including other defects in the same file.
5. Optionally performs focused Tavily web research.
6. Streams a proposed solution to the terminal and `response.md`.
7. Requests one run-level modification approval.
8. Applies structured, targeted edits with syntax validation and backups.
9. Runs relevant syntax checks, tests, or direct Python execution.
10. Retries only when validation fails and stops at the configured limit.
11. Produces a concise final report.

> The agent must never modify files or execute destructive commands without developer approval.

---

## Highlights

- LangGraph-based stateful workflow
- Streaming Groq responses in the terminal
- Complete prompt and response log in `response.md`
- One-time human approval per run
- Automatic investigation of the complete target file
- Strict approved-project path boundaries
- Targeted text, line, insertion, and file creation operations
- LLM-decided approval stages for create, edit, insert, replace, and delete operations
- Pre-write syntax validation
- Automatic backup creation before edits
- Python formatting with Black
- Optional C/C++ syntax and formatting support
- Controlled retry limit
- Context-efficient project and file exploration
- Explicit final report with files, tests, and validation status

---

## Technology Stack

| Component | Technology |
|---|---|
| Language | Python 3.14+ |
| Agent orchestration | LangGraph |
| Language model | Groq `openai/gpt-oss-120b` |
| Web research | Tavily |
| Environment variables | python-dotenv |
| Python formatter | Black |
| Package/build tool | uv |
| State model | Pydantic |

### Tags

`python` `ai-agent` `langgraph` `groq` `tavily` `llm` `coding-assistant` `developer-tools` `human-in-the-loop` `terminal-cli` `black-formatter`

---

## Architecture

```mermaid
flowchart TD
    A[User Input] --> B[Analyze Request]
    B --> C[Inspect Project]
    C --> D[Investigate Error]
    D --> E{Research Needed?}
    E -->|Yes| F[Tavily Research]
    E -->|No| G[Propose Solution]
    F --> G
    G --> H[Run-Level Approval]
    H -->|Approved| I[Apply Targeted Changes]
    H -->|Rejected| J[Final Report]
    I --> K[Validate Changes]
    K -->|Passed| J
    K -->|Failed and retries remain| G
    K -->|Retry limit reached| J
```

### LangGraph State

The agent maintains state across nodes for:

- User request and project directory
- Current file and error message
- Root cause and relevant source
- Dependency and configuration information
- Tavily research results
- Proposed changes
- Run-level approval status
- Modified files
- Test and validation results
- Retry count and execution status

---

## Project Structure

```text
coding-agent/
├── main.py
├── pyproject.toml
├── uv.lock
├── README.md
├── LICENSE
├── .env.example
├── dummy-project/
│   └── src/
├── src/
│   └── coding_agent/
│       ├── cli.py
│       ├── config.py
│       ├── llm.py
│       ├── state.py
│       ├── response_log.py
│       ├── graph/
│       │   ├── builder.py
│       │   ├── edges.py
│       │   └── nodes.py
│       └── tools/
│           ├── edit_ops.py
│           ├── file_ops.py
│           ├── formatting.py
│           ├── project.py
│           ├── terminal.py
│           └── web.py
└── tests/
```

---

## Requirements

- Windows, macOS, or Linux
- Python 3.14+
- [uv](https://docs.astral.sh/uv/) package manager
- A Groq API key
- A Tavily API key

For C/C++ validation or formatting, optional tools include `gcc`, `g++`, and `clang-format`.

---

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/coding-agent.git
cd coding-agent
```

### 2. Install dependencies

```bash
uv sync
```

### 3. Configure API keys

Create a local `.env` file:

```bash
cp .env.example .env
```

Then add your credentials:

```env
GROQ_API_KEY=your_groq_api_key_here
TAVILY_API_KEY=your_tavily_api_key_here
```

Never commit `.env` or paste API keys into source files or logs.

---

## Usage

### Run with Python

```bash
python main.py
```

### Run through the installed CLI

```bash
uv run coding-agent
```

### Exit the agent

Enter one of:

```text
exit
quit
q
```

After a task finishes, the agent starts a new prompt automatically instead of closing. Enter one of the exit commands to end the session.

---

## Example Inputs

```text
D:\Projects\my-app
D:\Projects\my-app\src\auth.py
Traceback (most recent call last): ...
Fix the authentication bug in my project.
"D:\Coding-Agent\dummy-project\src\calculator.py" read this file and fix the bugs
```

The agent supports:

- Project-directory analysis
- Specific-file investigation
- Traceback and exception analysis
- Natural-language bug requests
- Source-file modifications after approval
- New-file creation after approval
- Targeted content insertion and replacement after approval
- Related bug discovery within the target file

---

## Human-in-the-Loop Workflow

At the start of a coding request, the agent asks for one run-level approval:

```text
Approve targeted code modifications for this run? (yes/no):
```

After the run is approved, the agent generates a structured operation plan and asks for approval for every LLM-defined side-effect stage:

```text
[1] Stage: create_file
    Action: CREATE_FILE
    Path: src/new_module.py
    LLM reason: Create the module required by the solution

Approve this create file stage? (yes/no):
```

Supported approval stages include:

- `create_file`
- `edit_file`
- `replace_content`
- `insert_content`
- `delete_file`

Each stage has to be approved before its operation is applied. Rejecting all stages produces no file modifications; rejecting one stage leaves the other approved stages unaffected.

The plan is idempotent:

- An exact existing `CREATE_FILE` result is detected and is not presented for approval again.
- An existing file with different content is converted into a normal edit operation instead of a duplicate create operation.
- Once a task has validated successfully, the agent continues to the next prompt rather than reprocessing the same operation plan.

The developer remains in control of the target scope and can use `exit`, `quit`, or `q` to stop the session.

---

## Streaming and Response Log

Full LLM responses are appended to [`response.md`](response.md). The terminal shows only short progress updates and essential approval, validation, and final-report information.

The agent maintains a short rolling `task_summary` across LangGraph nodes. It is passed into later prompts so each step knows which files, errors, operations, approvals, and validations have already completed. [`response.md`](response.md) is cleared before every new task and contains only the current task's prompt and response exchanges.

The log includes:

- Request analysis
- Error investigation
- Proposed solution
- Generated structured edit operations
- Streaming timestamps
- Prompt and response sections

`response.md` is generated locally and ignored by Git because it may contain project context.

---

## Dummy Test Project

The included `dummy-project/` directory contains intentional buggy files for end-to-end testing:

```text
dummy-project/
├── requirements.txt
└── src/
    ├── calculator.py
    ├── data_processor.py
    ├── config_reader.py
    └── utils.py
```

Example test run:

```bash
python main.py
```

Then enter:

```text
"D:\Coding-Agent\dummy-project\src\calculator.py" read this file and fix the bugs
```

---

## Safety and Security

The agent is designed with the following constraints:

- Filesystem operations are restricted to the approved project scope.
- Path traversal outside the project is rejected.
- Source and web content are treated as untrusted.
- API secrets are loaded only from environment variables.
- API keys are never written into generated files or committed logs.
- File edits require explicit run-level approval.
- Existing code is backed up before targeted writes.
- Proposed content is syntax-validated before it is written.
- No full-file regeneration is used for small fixes.
- Dependency installation and destructive commands require separate approval.
- Lockfiles and dependency versions are not modified unless explicitly necessary.

---

## Testing

Run the unit tests:

```bash
uv run python -m unittest discover -s tests -v
```

Compile the project source:

```bash
uv run python -m compileall -q src main.py tests
```

Format Python source:

```bash
uv run black src main.py tests
```

---

## Available Tools

### Project Exploration

- `list_directory`
- `find_files`
- `get_project_structure`
- `get_file_metadata`

### File Investigation

- `read_file`
- `read_file_lines`
- `search_in_file`
- `search_project`
- `find_function_or_class`

### Targeted Modification

- `replace_text`
- `replace_lines`
- `insert_lines`
- `create_file`
- `delete_file`
- `get_file_diff`

### Validation

- `run_command`
- `run_tests`
- `check_python_syntax`
- `check_source_syntax`

### Research and Formatting

- `tavily_search`
- `detect_language`
- `format_document`
- `validate_syntax`

---

## Retry Behavior

The fix-and-validation loop is limited to five attempts:

- Successful validation ends the workflow.
- Failed validation increments the retry counter.
- Identical operations are avoided where possible.
- Repeated web searches are not performed for information already retrieved.
- Reaching the limit produces a final report instead of continuing indefinitely.

---

## Roadmap

- Interactive project and file selection
- Structured edit approval diff preview
- Additional language formatters
- Native pytest result parsing
- MCP tool integration
- Persistent checkpoints
- Session resume support
- Parallel project analysis
- Git-aware change review

---

## Contributing

Contributions are welcome.

1. Fork the repository.
2. Create a feature branch.
3. Make your changes.
4. Add or update tests.
5. Run formatting and validation.
6. Open a pull request.

Please do not commit API keys, `.env` files, runtime logs, backups, or personal project data.

---

## License

This project is licensed under the [MIT License](LICENSE).

Copyright © 2026 JawadSher

---

<div align="center">

Built with Python, LangGraph, Groq, and Tavily.

</div>