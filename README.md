<div align="center">

<h1 align="center"><img src="assets/hashcode.svg" alt="HashCode Logo" width="600"/></h1>


<p align="center"><strong>A terminal-first AI software engineer powered by Python, LangGraph, Groq, and Tavily</strong></p>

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

**HashCode** is an interactive, tool-using coding assistant built with LangGraph. It distinguishes casual conversation from project work before spending tokens on analysis: greetings, small talk, acknowledgements, capability questions, and general questions with no project reference are answered directly in one lightweight LLM request — no project discovery, approval prompt, or tool loop. Project directories, source files, tracebacks, and natural-language coding requests then follow a controlled investigation workflow:

1. Routes the request locally (`conversation` vs `project`) without an LLM call or project scan.
2. Classifies project input (directory, file, error, or bug request).
3. Inspects only the relevant project files and configuration.
4. Traces reported errors and searches for root causes.
5. Reads the complete target file, including other defects in the same file.
6. Optionally performs focused Tavily web research.
7. Runs the dynamic tool-calling runtime: the LLM proposes tool calls, the runtime validates arguments, applies permissions/approvals, executes authorized tools, and feeds results back until the model finishes or a safeguard stops the loop. A completed answer with no file changes is reported directly; a stopped or proposal-based flow falls back to the classic proposal path.
8. Streams a proposed solution to the terminal and `response.md`.
9. Requests one run-level modification approval (Build mode project requests only).
10. Applies structured, targeted edits with syntax validation and backups.
11. Runs relevant syntax checks, tests, or direct Python execution.
12. Retries only when validation fails and stops at the configured limit.
13. Produces a concise final report.

> The agent must never modify files or execute destructive commands without developer approval.

---

## Highlights

- LangGraph-based stateful workflow with checkpointing
- Intent-aware routing: casual conversation (`hi`, `how are you?`, `thanks`, capability questions, general questions with no project reference) is answered directly without project discovery, approval prompts, or tool calls
- Direct answer completion: when the dynamic loop answers without changing files in Build mode, the answer is reported without extra proposal/approval LLM calls
- Streaming Groq responses in the terminal
- Complete prompt and response log in `response.md`
- Structured JSONL event log (`events.jsonl`) for tool calls, permission decisions, and approvals
- One-time human approval per run
- Centralized permission and approval engine (`permissions/`: `allow` / `ask` / `deny` decisions, `ask` / `auto` / `readonly` modes, configurable rules, secret-file and protected-path denials, saved rules, session approvals)
- Agent modes (`build` / `plan` / `explore` / `review`) enforced in the permission engine and runtime, with mode-specific tool surfaces and read-only restrictions
- Centralized tool registry with JSON schemas, permission categories, risk classifications, and functional tool groups for all 29 tools
- Dynamic LLM tool-loop with schema validation, permission gating, and a curated 13-tool starter set (including read-only Git inspection)
- Runtime safeguards: step/call limits, repeated-call and doom-loop detection, output truncation, and parallel read-only calls
- Project discovery (languages, frameworks, package managers, important directories, test/build commands, Git status)
- Relevant-code retrieval (symbol search, small code sections, imports/local dependencies) instead of dumping the project
- Project instructions (`AGENTS.md` / `CLAUDE.md` / `README.md`) and `@file` mentions in context
- Token-budgeted context assembly with conversation compaction and tool-output management
- Automatic investigation of the complete target file
- Strict approved-project path boundaries, including traversal and symlink/junction escape prevention
- Targeted text, line, insertion, and file creation operations
- LLM-decided approval stages for create, edit, insert, replace, and delete operations, with diff previews
- Pre-write and post-write syntax validation with byte-exact restore on failure
- Encoding/BOM and line-ending preservation for edits
- Automatic numbered backup creation before edits
- Session-scoped change journal with conflict-aware reverse rollback
- Read-only Git status/diff/log tools plus approval-gated, session-verified `git_restore`
- Structured verification lifecycle (inspect, diff, syntax, tests, lint) with bounded recovery and an evidence-based final report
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

Full architecture documentation with diagrams and extension guides lives in [docs/architecture.md](docs/architecture.md).

```mermaid
flowchart TD
    A[User Input] --> IR{Local Intent Router}
    IR -->|Conversation| DR[Direct Response]
    DR --> R[Final Report]
    IR -->|Project request| B[Analyze Request]
    B --> C[Inspect Project]
    C --> D[Investigate Error]
    D --> E{Research Needed?}
    E -->|Yes| F[Tavily Research]
    E -->|No| G[Agent Tool-Loop]
    F --> G
    G -->|Changes applied| L[Validate Changes]
    G -->|Completed answer, no changes| R
    G -->|Stopped or proposal needed| H[Propose Solution]
    H --> RA[Run-Level Approval]
    RA -->|Approved| J[Apply Targeted Changes]
    RA -->|Rejected| R
    J --> L[Validate Changes]
    L -->|Passed| R
    L -->|Failed and retries remain| H
    L -->|Retry limit reached| R
```

### LangGraph State

The agent maintains state across nodes for:

- User request and project directory
- Request intent (`conversation` / `project`) and direct-response text
- Current file and error message
- Root cause and relevant source
- Dependency and configuration information
- Tavily research results
- Proposed changes
- Run-level approval status
- Modified files
- Test and validation results
- Retry count and execution status
- Agent tool-loop findings and step count
- Permission mode, agent mode, and session allowlist
- Project profile (languages, frameworks, package managers, commands, Git status)
- Project instructions and `@mentioned` files
- Retrieved relevant code, inspected files, context token estimate, and compaction count
- Verification evidence, test/lint status, and created/rejected/skipped operation tracking

### Orchestration and Ownership

LangGraph remains the high-level workflow orchestrator. The dynamic LLM tool-calling loop is one runtime component invoked from one graph node, not a second workflow implemented beside the graph.

| Concern | Single owner |
|---|---|
| Workflow state transitions and routing | `graph/` (`builder.py`, `edges.py`, `nodes.py`) |
| LLM ↔ tool conversation loop | `runtime/agent_loop.py` |
| Tool-call validation, permission/approval gating, execution | `runtime/tool_executor.py` |
| Tool implementations and result envelopes | `tools/` through `ToolRegistry.execute` |
| Applying an approved batch of edit operations | `graph/nodes.apply_changes` (same registry) |

The runtime has no dependency on LangGraph or on the graph package. The graph's only entry into the runtime is `nodes.agent_loop`, which calls `run_agent_loop` once and maps its structured result onto `AgentState`. The classic proposal/approval path is not a second LLM loop: it applies an already-approved, deterministic list of operations. `tests/test_architecture.py` enforces these boundaries.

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
├── docs/
│   ├── architecture.md
│   └── architecture-assessment.md
├── dummy-project/
│   └── src/
├── src/
│   └── coding_agent/
│       ├── cli.py
│       ├── config.py
│       ├── context/
│       │   ├── __init__.py
│       │   ├── compaction.py
│       │   ├── instructions.py
│       │   ├── project.py
│       │   └── retrieval.py
│       ├── events.py
│       ├── llm.py
│       ├── permissions/
│       │   ├── __init__.py
│       │   ├── approval.py
│       │   ├── engine.py
│       │   └── rules.py
│       ├── state.py
│       ├── verification.py
│       ├── response_log.py
│       ├── runtime/
│       │   ├── agent_loop.py
│       │   ├── session.py
│       │   └── tool_executor.py
│       ├── graph/
│       │   ├── builder.py
│       │   ├── edges.py
│       │   └── nodes.py
│       └── tools/
│           ├── change_tracker.py
│           ├── edit_ops.py
│           ├── file_ops.py
│           ├── formatting.py
│           ├── git_ops.py
│           ├── path_utils.py
│           ├── project.py
│           ├── registry.py
│           ├── terminal.py
│           ├── text_io.py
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
# Optional overrides:
# GROQ_MODEL=openai/gpt-oss-120b
# CODING_AGENT_MODE=build
# CODING_AGENT_PERMISSION_MODE=ask
# CODING_AGENT_AGENT_LOOP=1
# CODING_AGENT_DEBUG=0
```

Never commit `.env` or paste API keys into source files or logs.

---

## Usage

The interactive terminal opens with the scaled HashCode wordmark rendered from
`assets/hashcode.svg`, a compact project/mode header, and an input footer that
shows the active mode, permission setting, model, and keyboard shortcuts. Press
Enter to send and Ctrl+Enter to add a line. Task results use compact summaries;
provider errors are shown once with their actionable reason. The interface uses
a restrained monochrome theme by default. Use
`/help` to see commands, `/theme` to list themes, and `/theme nord` (or
`tokyo-night`, `catppuccin-mocha`, `dracula`, `monochrome`) to switch and save a
preference. `/mode` displays the current mode; `/mode build`, `/mode plan`,
`/mode explore`, or `/mode review` changes the session mode. `/status`, `/clear`,
and `/exit` are also available. Commands are handled locally and are not sent
to the model. Preferences use `%APPDATA%/hashcode/config.json` on Windows and
`$XDG_CONFIG_HOME/hashcode/config.json` (or `~/.config/hashcode/config.json`) on
Linux and macOS. `NO_COLOR` disables color, and piped/non-TTY sessions use plain
input and output.

### Run with Python

Run through the project environment so all declared dependencies are available:

```bash
uv run python main.py
```

If you prefer calling `python` directly, activate the environment first
(`.venv\Scripts\activate` on Windows, `source .venv/bin/activate` on macOS/Linux)
or use `.venv\Scripts\python main.py`. Running `main.py` with an unrelated
system Python fails with `ModuleNotFoundError` for dependencies such as `rich`.

### Run through the installed CLI

```bash
uv run coding-agent
```

### Exit the agent

Enter one of:

```text
/exit
exit
quit
q
```

You can also press `Ctrl+D` (or close the input stream) to exit immediately. The startup header lists these options. After a task finishes, the agent starts a new prompt automatically instead of closing, so use one of the exit commands to end the session. `Ctrl+C` while typing only cancels the current input.

In an interactive terminal, press `Enter` to submit a request. Press `Ctrl+J` to insert a newline in the request. Some terminals can map `Shift+Enter` to `Ctrl+J`; terminals that send the same key code for `Enter` and `Shift+Enter` need a terminal keybinding to distinguish them.

### Conversation vs project requests

Each non-command message is routed locally (no LLM call, no tokens) before any model request or project scan:

| Message | Route | What runs |
|---|---|---|
| `Hi, how are you?`, `hello`, `thanks`, `who are you?`, `what can you do?`, `what is 2+2` | **Conversation** | One lightweight LLM reply. No project discovery, file reads, code retrieval, Git inspection, run-level approval prompt, tool loop, verification, or file changes. |
| `analyze my project`, `fix app.py`, `review src/auth.py`, `run the tests`, a traceback, an `@file` mention, or any message with a path/coding verb | **Project** | Request analysis → project inspection → dynamic tool loop → verification/proposal/approval as needed → final report. |

Rules:

- Project cues always win. A greeting attached to real work (`hi, fix app.py`) or a request that asks to check/analyze code (`hi, check my project`) follows the project workflow.
- Questions that refer to the current context (`what does this do?`, `why does it fail?`) or ask about the user's code stay on the project route.
- When in doubt the router chooses project work, so a real task is never downgraded to small talk.
- In Build mode, a project tool loop that completes with a final answer and no file changes is reported directly instead of triggering extra proposal and operation-generation LLM calls.
- Conversational replies are recorded in `response.md`, emit `request_intent`, `direct_response`, and `final_report` events, and return to the prompt for the next request.

The classifier lives in [intent.py](src/coding_agent/intent.py); routing is applied in `graph/nodes.py` (`user_input`, `direct_response`, `final_report`) and `graph/edges.py` (`route_after_user_input`, `route_after_agent_loop`).

---

## Example Inputs

Casual conversation (answered directly, no project scan):

```text
Hi, how are you?
thanks!
what can you do?
```

Project work (runs project analysis and the tool loop):

```text
analyze my project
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
- `@file` / `@folder` mentions to pull specific paths into context
- Project instructions from `AGENTS.md`, `CLAUDE.md`, `.cursorrules`, or `README.md`

---

## Human-in-the-Loop Workflow

At the start of a coding project request in Build mode, the agent asks for one run-level approval. Conversational messages and read-only modes skip this prompt:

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
- `delete_folder`
- `delete_project`

Each stage has to be approved before its operation is applied. Rejecting all stages produces no file modifications; rejecting one stage leaves the other approved stages unaffected. Edit stages show a unified diff preview before the prompt.

### Permission and Approval Engine

Every tool execution passes through the centralized engine in [permissions/](/D:/Coding-Agent/src/coding_agent/permissions) — whether the call came from the LLM tool-loop or from a graph operation plan. The LLM chooses the tool; the runtime decides whether it may run.

- `rules.py` — configurable rules: secret-file patterns, protected project/system paths, dangerous/install/potentially-destructive command patterns, safe validation commands, per-tool overrides, and JSON-backed saved rules. Defaults are examples, not hard-coded universal law.
- `engine.py` — `PermissionEngine` returns an `allow` / `ask` / `deny` decision with the triggering rule and a reason. `PermissionPolicy` preserves the legacy facade used by the graph and runtime (`evaluate`, `classify`, `confirm_stage`, `grant_session`, `remember_rule`).
- `approval.py` — one approval prompt showing the stage, tool name, description, operation, target file/resource, arguments or command, risk, permission decision, reason approval is needed, and a diff/deletion preview where applicable.

| Decision | Typical scope |
|---|---|
| `allow` | Project reads, directory listing, code search, Git status, and approved safe validation commands |
| `ask` | File create/modify/delete, dependency installs, destructive or potentially destructive commands, and external resources where policy requires approval |
| `deny` | Paths outside the project boundary, secret files unless separately authorized, protected system/project paths, and policy-prohibited commands |

Hard security checks run before modes, overrides, saved rules, and session approvals, so nothing can silently allow a boundary escape, protected path, secret file, or forbidden command. LLM-supplied risk or permission metadata is ignored; the registry's declaration is authoritative.

| Mode | Behavior |
|---|---|
| `ask` (default) | Prompt for every side-effecting stage |
| `auto` | Allow edits/creates; deletions, installs, and destructive commands still require approval |
| `readonly` | Deny all side effects; read-only tools are allowed after hard checks |

Set the mode with `CODING_AGENT_PERMISSION_MODE` in `.env`. Secret access is controlled separately: `CODING_AGENT_SECRET_FILE_POLICY` accepts `deny` (default), `ask`, or `allow`, so `.env` access must be authorized explicitly and never follows the general permission mode. `.env.example`-style templates are not treated as secret files. Optional saved per-tool decisions can be loaded with `CODING_AGENT_PERMISSION_RULES_PATH` (a JSON file such as `{"tool_decisions": {"replace_text": "allow"}}`).

Approvals support approve once (`yes`) or reject once (`no`); answering `always` grants a session-scoped approval for that tool without disabling hard security checks. Deletions keep their typed confirmation scaled to the blast radius. The graph re-evaluates permissions at apply time and requires a runtime-issued approval receipt for every `ask` operation, so an approved plan whose arguments change cannot execute unreviewed.

### Agent Modes

Agent modes are a separate, higher-level capability control from permission modes. Permission modes decide **how** side effects are approved; agent modes decide **what the agent may do at all**. Set the mode with `CODING_AGENT_MODE` in `.env` (default: `build`; unknown values fall back to `build`). Mode restrictions are enforced in [modes.py](/D:/HashCode/src/coding_agent/modes.py), the permission engine, the runtime tool executor, and the graph — not only in system prompts.

| Agent mode | Purpose | Tool surface and restrictions |
|---|---|---|
| `build` (default) | Implement features and modify code | Full starter tool set; writes, deletions, and commands follow the permission policy |
| `plan` | Analyze a task and produce an implementation plan | Read, search, dependency/structure inspection, and static syntax checks only; no file changes, destructive actions, or command execution |
| `explore` | Understand a project or investigate code | Strictly read-only project structure, file reading, search, and static checks; no writes or execution |
| `review` | Review changes and identify bugs/security problems | Read-only tools plus `run_tests` and `run_command` limited to safe validation commands (tests, linters, type checks, and read-only Git commands such as `git diff` / `git status`); no automatic modifications |

Non-build modes filter the tool definitions offered to the model, deny disallowed tools and capabilities in `PermissionEngine` (rule `agent_mode`) and again in the runtime (structured `mode_restricted` denial), skip the modification approval prompt, route directly to the final report without planning or applying edits, and refuse edit generation/application even if called directly. Review mode still respects a `readonly` permission mode. Build mode keeps the existing approval and permission behavior unchanged.

### Tool Registry and Dynamic Agent Runtime

All 29 tools are registered in [registry.py](/D:/Coding-Agent/src/coding_agent/tools/registry.py) with a unique name, description, JSON input schema, execution handler, permission category (`read` / `write` / `execute` / `destructive`), risk classification, functional category, and approval stage. The registry powers native LLM tool-calling, argument validation, permission classification, execution, and result normalization — adding a tool is a one-line registration.

Tools are grouped into functional categories (`project`, `files`, `search`, `editing`, `validation`, `execution`, `git`, `web`, `deletion`). The LLM sees a category-prefixed tool description plus a category-grouped catalog, so it can choose the right category before selecting a tool. `openai_tools(names=..., categories=...)` keeps the exposed surface small and extensible.

Every call made through `REGISTRY.execute()` returns one normalized envelope:

```json
{"success": true, "tool": "read_file", "result": {"content": "..."}, "error": null, "duration_ms": 3, "truncated": false}
```

Unknown tools, malformed arguments, schema violations, handler exceptions, and oversized outputs are all converted into this shape instead of crashing the agent. `dispatch()` remains available for legacy raw callers.

Native tool calling lives in `LLMClient.chat_with_tools()` ([llm.py](/D:/Coding-Agent/src/coding_agent/llm.py)). It sends Groq's OpenAI-compatible function definitions with `tool_choice="auto"` (verified against the Groq SDK and model docs for `openai/gpt-oss-120b`), accepts per-call model overrides (`model`, `temperature`, `max_tokens`), and returns a normalized response (`content`, `tool_calls`, `finish_reason`, `has_tool_calls`). Each tool call carries its `id`, `name`, parsed `arguments`, `raw_arguments`, and validation metadata. Malformed JSON, unknown or unoffered tools, and schema-invalid arguments are reported in-band rather than raised, and the client never executes tools or checks permissions — that remains the runtime's job.

The dynamic runtime lives in [runtime/](/D:/Coding-Agent/src/coding_agent/runtime):

- `agent_loop.py` — the LLM ↔ tool conversation loop, bounded by max steps and max tool calls per turn.
- `tool_executor.py` — validates each tool name/arguments, enforces the project path boundary, classifies the call with the permission engine, requests approval when needed, executes authorized tools through the registry, and forwards the normalized result to the model.
- `session.py` — per-run conversation, counters, repeated-call detection, and change tracking.

The model is offered a curated 13-tool starter set (`list_directory`, `get_project_structure`, `read_file`, `search_project`, `find_function_or_class`, `get_file_diff`, `git_status`, `git_diff`, `git_log`, `create_file`, `replace_text`, `run_tests`, `run_command`) in Build mode. Plan, Explore, and Review modes replace this surface with the read-only or safe-validation tools allowed by that mode, and the runtime re-checks every call against the active agent mode. Writes and commands follow the permission policy; rejected calls are returned to the model as structured denials so it can adapt. If the loop applies changes, the graph routes to validation. If it completes with a final answer and no file changes in Build mode, the graph shows that answer directly instead of spending extra LLM calls on the proposal/approval stages. If the loop stops at a safeguard (step limit, doom loop, malformed output) or the mode is non-build, the classic proposal/approval flow remains the fallback. Safeguards include step/call limits, repeated-call and doom-loop detection, read-only timeouts, output-size limits, and parallel execution only for independent read-only calls. Disable the loop with `CODING_AGENT_AGENT_LOOP=0`.

### File Safety, Encoding, and Rollback

All file, search, project, formatting, and Git paths are resolved through `tools/path_utils.resolve_project_path` against the approved project root. Traversal (`..`), outside absolute paths, and symlink/junction escapes are rejected; search and structure traversal skip reparse-point escapes, and deleting a symlink removes the link without touching its target.

Before an existing file is modified or deleted, a safety copy is written next to it as `<name>.coding-agent.bak` (numbered `.coding-agent.N.bak` when an earlier backup exists, so backups are never overwritten). Edits return a unified diff and show it in approval prompts. `tools/text_io.py` preserves UTF-8 with or without BOM, UTF-16/UTF-32 BOM files, and legacy cp1252/latin-1 fallbacks, along with the original newline style. Proposed content is syntax-validated before writing; after writing (and any formatter pass), syntax is validated again and the exact previous bytes are restored if validation fails. Validation failures are reported in tool results and in the final report.

A session-scoped `ChangeJournal` (`tools/change_tracker.py`) records exact before/after bytes and metadata for every create, modify, and delete. Rollback runs in reverse order, is exposed through `rollback_changes(state)` and `AgentSession.rollback_changes()`, and refuses to overwrite files changed by the user after the agent wrote them, reporting conflicts instead. If an approved apply batch fails partway through, changes from that batch are rolled back automatically. The final report lists tracked changes, validation errors, and this rollback strategy.

Git integration lives in `tools/git_ops.py`. `git_status`, `git_diff`, and `git_log` are read-only inspection tools (Git is invoked with argument lists, never a shell) and are part of the starter set. Before any mutating tool runs in a dirty repository, the runtime requires a successful Git inspection (`git_status`/`git_diff`) and returns a `git_inspection_required` denial until the existing user changes have been inspected; clean repositories are recognized automatically. `git_restore` requires approval, targets one explicit project file, refuses to restore an entire project, and refuses to discard changes not made by the current agent session unless the caller explicitly passes `allow_unrelated=True`. The agent is instructed never to commit, push, or discard unrelated user changes automatically, and no Git tool commits or pushes.

### Verification and Recovery

Successful tool execution is not treated as proof that a task is complete. The `validate_changes` node runs the Phase 8 verification lifecycle in [verification.py](/D:/HashCode/src/coding_agent/verification.py):

1. **Inspect** every modified file (existence, readability, encoding, size; approved deletions are expected to be gone).
2. **Generate a diff** from the exact before/after bytes recorded in the session change journal.
3. **Run syntax checks** for the modified files.
4. **Run relevant tests** when a test suite exists, or execute modified Python entry files directly when it does not.
5. **Run linting/formatting** where the project explicitly configures it (`[tool.ruff]`, `[tool.black]`, `[tool.pylint]`, `.flake8`, `ruff.toml`, `.pylintrc`, ...).
6. **Inspect errors** and aggregate every failure into `validation_errors`.

Results are stored as structured evidence on the graph state: `verification_steps`, `verification_diff`, `tests_executed`, `tests_status`, `lint_status`, and `lint_results`. A test status is `passed` only when a runner actually executed and returned success; when no tests exist the status is `not_run` and the agent says so instead of claiming test success. The same rule applies to lint: a configured but unavailable tool is recorded as skipped, never passed.

On failure the graph routes back to `propose_solution` with the errors, verification steps, and diff in the correction prompt, then any additional modifications go through the normal approval flow again. `retry_count` is incremented on each failed verification and bounded by `max_retries`, after which the agent stops and reports instead of looping forever.

The final report lists what changed, files created/modified/deleted, verification results, tests executed and their status, lint status, important implementation decisions, remaining issues, and rejected/skipped operations.

### Context Engineering

Context is assembled by [context/](/D:/Coding-Agent/src/coding_agent/context) within a token budget — the full project is never dumped into the prompt:

- **Project discovery** (`project.py`): identifies the project root, detects languages, frameworks, package managers, important source/test directories, likely test/build commands, relevant config files, the directory structure, and read-only Git status when available.
- **Project instructions** (`instructions.py`): loads the most specific instruction file (`AGENTS.md`, `CLAUDE.md`, `.cursorrules`, `.github/copilot-instructions.md`, `.cursor/rules`, or `README.md`). Instructions are treated as untrusted project content and never override runtime security policies or permissions.
- **Relevant code retrieval** (`retrieval.py`): extracts symbols and paths from the request, searches source files, returns small code sections with imports and definitions, and follows a few local dependencies instead of reading every file.
- **Mentions and bounded assembly** (`__init__.py`): resolves `@path` mentions inside the project boundary (secret files are skipped), adds the rolling task summary, target file content, config files, retrieved code, and research results, then truncates to the token budget.
- **Context management** (`compaction.py`): tracks estimated context tokens, bounds large tool outputs, and summarizes older agent-loop interactions when the conversation approaches the budget. Compaction preserves the system prompt, the original user request, recent tool turns, user constraints, inspected/changed files, pending operations, approval decisions, test results, and execution status.

`inspect_project` stores the discovered profile and retrieved code on `AgentState`; the dynamic loop and proposal flow include this summary in their prompts. Final reports and events log the estimated context size and compaction count.

### Events Log

Every meaningful step is appended as JSON to `events.jsonl` (cleared per task, git-ignored) for inspection and replay. Events carry a timestamp, a `type`, and the active `session_id` (the CLI `thread_id` or the runtime session ID) so runs and tasks can be distinguished.

The lifecycle is covered end to end:

| Lifecycle stage | Event type(s) |
|---|---|
| User request received | `user_request` |
| Request routed by intent | `request_intent` |
| Direct conversational reply | `direct_response`, `direct_response_error` |
| Project context loaded | `project_context_loaded` |
| LLM request / response | `llm_request`, `llm_response`, `llm_error` |
| Tool selected | `tool_selected` (plus the legacy `tool_call`) |
| Arguments validated | `arguments_validated`, `tool_call_invalid` |
| Permission decision | `permission_decision` |
| Approval result | `approval_result`, `approval_granted`, `approval_denied` |
| Tool execution | `tool_execution` |
| Tool result | `tool_result` |
| Validation result | `verification_result`, `rollback` |
| Retry or recovery | `retry`, `retry_exhausted`, `agent_loop_stopped` |
| Final completion | `final_report`, `final_completion` |

Events record observable facts and metadata (tool name, decision, rule, reason, duration, status, counts) rather than a model's claimed explanation of its choices. Prompts, replies, and file contents are never written to the log, and values that look like secrets are redacted.

**Debug mode:** set `CODING_AGENT_DEBUG=1` to add `debug.*` events (offered tool surface, per-step model output shape, selected tool with argument keys, argument previews that summarize content as `<N chars>` instead of the body, and permission inputs/outcome). This makes tool selection traceable without treating model narration as trustworthy reasoning.

### Deletion with Approval

When you ask the agent to delete a file, a folder, or the whole project, it proposes a deletion operation and asks for approval before anything is removed. The confirmation strength scales with the blast radius:

| Target | Confirmation required |
|---|---|
| Single file (`DELETE_FILE`) | `yes` |
| Folder and its contents (`DELETE_PATH`) | Type `DELETE` |
| Entire project folder (`DELETE_PATH` on `.`) | Type `DELETE <project-folder-name>` |

Before asking, the agent shows a deletion preview: file/folder counts, total size, and the paths that will be removed. A backup is always kept next to the target as `<name>.coding-agent.bak` before removal (numbered if an earlier backup already exists), so a deletion can be undone by renaming the backup back. Deletions are restricted to the approved project directory — paths outside it are refused — and symlinks are removed as links without following their targets. Successful deletions are also recorded in the session change journal so `rollback_changes()` can restore exact original bytes without overwriting later user work.

Example requests:

```text
Delete the obsolete file src/old_module.py
Delete the whole src/old_module folder
Delete this entire project folder
```

The plan is idempotent:

- An exact existing `CREATE_FILE` result is detected and is not presented for approval again.
- A deletion whose target is already gone is detected and is not presented for approval again.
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

`response.md` is generated locally and ignored by Git because it may contain project context. The structured [`events.jsonl`](events.jsonl) log records tool calls, permission decisions, approvals, and validation outcomes in the same way.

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

- Filesystem operations are restricted to the approved project scope; paths are resolved against that root and traversal or symlink/junction escapes are rejected for reads, searches, writes, and deletes.
- Every LLM tool call is schema-validated and classified by the permission engine before execution; denied or rejected calls are returned as structured results, never executed.
- Source and web content are treated as untrusted.
- API secrets are loaded only from environment variables.
- API keys are never written into generated files or committed logs.
- File edits require explicit run-level approval.
- Existing code is backed up before targeted writes or deletes; backups use numbered names rather than overwriting earlier copies.
- Deletions require a preview plus confirmation scaled to the target (typed `DELETE` for folders, `DELETE <project-name>` for the whole project), and a `<name>.coding-agent.bak` backup is kept before removal; symlinks are removed as links without touching their targets.
- Proposed content is syntax-validated before it is written and validated again after writing; failures restore the previous bytes and are reported.
- Edits preserve existing file encoding, BOM, and line-ending conventions.
- Exact session changes are tracked for reverse rollback, which reports conflicts instead of overwriting later user edits.
- In a dirty Git repository, mutating tools require prior Git inspection; unrelated user changes are never automatically discarded, committed, or pushed.
- No full-file regeneration is used for small fixes.
- Dependency installation and destructive commands require separate approval; `git commit`, `push`, `merge`, `rebase`, and `tag` commands are treated as potentially destructive.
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

Run one test module:

```bash
uv run python -m unittest discover -s tests -p "test_runtime.py" -v
```

Format Python source:

```bash
uv run black src main.py tests
```

Tests use mocked LLM responses and temporary directories; none make paid API calls. See [docs/architecture.md §12](docs/architecture.md#12-how-to-run-tests) for the full testing notes.

---

## Available Tools

### Dynamic Loop Starter Set

Exposed to the LLM in the dynamic runtime: `list_directory`, `get_project_structure`, `read_file`, `search_project`, `find_function_or_class`, `get_file_diff`, `git_status`, `git_diff`, `git_log`, `create_file`, `replace_text`, `run_tests`, `run_command`. `git_restore` is registered and approval-gated but intentionally excluded from the default starter set.

Tools are categorized so the model can choose a category before a specific tool:

| Category | Tools |
|---|---|
| `project` | `list_directory`, `find_files`, `get_project_structure`, `get_file_metadata` |
| `files` | `read_file`, `read_file_lines` |
| `search` | `search_in_file`, `search_project`, `find_function_or_class` |
| `editing` | `get_file_diff`, `replace_text`, `replace_lines`, `insert_lines`, `create_file` |
| `validation` | `detect_language`, `validate_syntax`, `check_python_syntax`, `check_source_syntax` |
| `execution` | `run_command`, `run_tests` |
| `git` | `git_status`, `git_diff`, `git_log`, `git_restore` |
| `web` | `tavily_search` |
| `deletion` | `preview_delete`, `delete_file`, `delete_directory`, `delete_path` |

### Git Integration

- `git_status` — read-only branch and working-tree summary (staged, unstaged, untracked, clean).
- `git_diff` — read-only unified diff for the project or one file, with optional staged/context arguments.
- `git_log` — read-only recent commit history, optionally filtered to one file.
- `git_restore` — destructive, approval-gated restore of one explicit project file from the Git index. It refuses whole-project restores and refuses to discard changes not provably made by the current agent session unless `allow_unrelated=True` is explicitly supplied with user approval.

Git tools validate paths through the approved project root, reject `.git` internals, invoke Git with explicit argument lists (no shell), and never commit or push.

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
- `delete_directory`
- `delete_path`
- `preview_delete`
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

## Extending the Agent

### Add a tool

1. Implement a handler under `tools/` (return a dict; resolve path arguments with `resolve_project_path`).
2. Register a `ToolSpec` in `_build_registry()` in `tools/registry.py` with a unique name, description, JSON schema, category, permission, risk, handler, and `read_only`.
3. Expose it to the model through `STARTER_TOOL_NAMES` (Build) and/or the mode tool lists in `modes.py`.
4. Add registry, runtime, and safety tests.

Full walkthrough with code: [docs/architecture.md §10](docs/architecture.md#10-how-to-add-a-new-tool).

### Add a permission rule

- Per-tool override: `PermissionPolicy(tool_overrides={"replace_text": "ask"})`.
- Saved JSON rules: `{"tool_decisions": {"replace_text": "allow"}}` loaded via `CODING_AGENT_PERMISSION_RULES_PATH`.
- New command/path class: extend the `PermissionRules` patterns in `permissions/rules.py`.

Hard security denials (project boundary, secret files, protected paths, dangerous commands) cannot be overridden by any rule. Full details: [docs/architecture.md §11](docs/architecture.md#11-how-to-add-a-new-permission-rule).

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
