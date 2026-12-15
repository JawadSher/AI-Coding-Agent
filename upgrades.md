# Task: Upgrade My Existing AI Coding Agent into a Dynamic Tool-Calling Coding Agent

## 1. Your Role

Act as a senior AI Agent Engineer and Software Architect.

Your task is to upgrade my existing Python-based AI Coding Agent into a more capable, reliable, and extensible coding agent inspired by the architectural concepts used in OpenCode and VS Code Agent Mode.

Do not blindly copy their implementations. Understand the engineering principles behind them and apply appropriate designs to my existing project.

Think carefully about architecture, execution flow, security, context management, tool selection, and user approval.

**Important:** You are modifying an existing project, not creating a new one from scratch.

---

## 2. First: Understand the Existing Project

Before modifying anything:

1. Inspect the complete project directory structure.
2. Read the README and project documentation.
3. Inspect the LangGraph graph builder and all graph nodes.
4. Understand the current AgentState and how state moves between nodes.
5. Inspect the LLM client and identify how Groq API requests are currently handled.
6. Inspect every existing tool module and understand its input/output behavior.
7. Inspect the current approval mechanism.
8. Inspect file-operation safeguards, including path validation, backups, and syntax validation.
9. Inspect error handling, retry logic, and test execution.
10. Identify duplicated logic and architectural weaknesses.

Create an internal architecture assessment before implementation.

Do not assume that the existing implementation behaves exactly as described in this prompt. Verify everything against the actual source code.

Preserve working functionality unless there is a clear technical reason to change it.

---

## 3. Main Objective

The current agent relies heavily on predefined LangGraph nodes and predefined execution sequences.

I want to introduce a dynamic tool-calling architecture where:

- The LLM can inspect the user's request.
- The LLM can decide which available tool is relevant.
- The LLM can request one or multiple tool calls.
- The runtime validates the requested tool and its arguments.
- A permission engine decides whether the operation is allowed, requires approval, or must be denied.
- The runtime executes authorized tools.
- Tool results are returned to the LLM.
- The LLM can use those results to decide what to do next.
- The process continues until the task is completed or execution must stop.

The LLM should be responsible for reasoning and proposing actions.

The application runtime must remain responsible for execution, permissions, validation, and security.

**Do not allow the LLM to directly execute arbitrary Python code, shell commands, or filesystem operations.**

---

# PHASE 1 — Build a Centralized Tool Registry

## Objective

Currently, tools are distributed across different modules.

Introduce a centralized tool registry so the agent can discover and execute tools through a consistent interface.

## Requirements

1. Inspect all existing tools.
2. Preserve existing tool implementations wherever possible.
3. Create a centralized registry.
4. Register tools using consistent definitions.
5. Each tool must have:
   - A unique name.
   - A clear description.
   - A typed input schema.
   - An execution function.
   - A permission category.
   - A risk classification.
6. Validate tool arguments before execution.
7. Handle invalid tool names and malformed arguments.
8. Normalize tool results into a consistent response format.
9. Handle tool execution errors without crashing the entire agent.
10. Also divide all the tools categorically so the LLM can't confuse to read all the tools for calling one tool, so the can choose the tool easyly through category vise.

Example conceptual tool definition:

```python
{
    "name": "read_file",
    "description": "Read the contents of a file inside the approved project directory.",
    "input_schema": {
        "path": "string"
    },
    "permission": "read",
    "risk": "low"
}
```

This is an illustrative structure. Choose a proper implementation using Python types, Pydantic, or another suitable approach.

## Important

Do not expose all 28 existing tools to the LLM immediately.

Initially select a small, useful group of tools:

- list_directory
- get_project_structure
- read_file
- search_project
- find_function_or_class
- get_file_diff
- create_file
- replace_text
- run_tests
- run_command

Keep the registry extensible so additional tools can be enabled later.

---

# PHASE 2 — Implement Native LLM Tool Calling

## Objective

Upgrade the existing LLM client to support native function/tool calling through the Groq API.

First, inspect the current Groq SDK and model documentation to verify the supported tool-calling format for the configured model.

Do not invent API parameters or assume every model supports the same features.

## Requirements

1. Inspect the existing LLMClient.
2. Preserve existing text-based chat and structured-output functionality.
3. Add a method that accepts:
   - Conversation messages.
   - Available tool definitions.
   - Model configuration.
4. Send tool definitions using the provider's supported format.
5. Parse tool-call responses.
6. Extract:
   - Tool name.
   - Tool-call ID.
   - Arguments.
7. Validate arguments against the registered tool schema.
8. Handle malformed JSON and invalid tool calls.
9. Return a normalized response to the agent runtime.

The client must support both:

- Normal assistant responses.
- Assistant responses containing tool calls.

Do not make the LLM client responsible for executing tools or checking permissions.

## Expected behavior

If the user asks:

"Find the authentication logic in my project and explain how it works."

The model should be able to request tools such as:

1. get_project_structure
2. search_project
3. find_function_or_class
4. read_file

The runtime executes them and sends the results back to the model.

The model then produces the final explanation.

---

# PHASE 3 — Implement a Dynamic Agent Execution Loop

## Objective

This is the most important part of the upgrade.

Create a dedicated runtime that manages the interaction between the LLM and the tool registry.

Suggested file:

```text
runtime/
    agent_loop.py
    tool_executor.py
    session.py
```

## Execution flow

Implement the following lifecycle:

1. Receive the user's request.
2. Initialize the conversation.
3. Load relevant project context.
4. Retrieve the available tool definitions.
5. Send the conversation and tool definitions to the LLM.
6. Check the response.
7. If the response contains no tool calls, return the final answer.
8. If tool calls exist:
   - Validate the tool name.
   - Validate arguments.
   - Check permissions.
   - Request approval if required.
   - Execute authorized tools.
   - Capture results and errors.
   - Append tool-call results to the conversation using the provider's required format.
9. Send the updated conversation back to the LLM.
10. Repeat until the model finishes or an execution limit is reached.

## Execution safeguards

Implement:

- Maximum agent steps.
- Maximum tool calls per turn.
- Tool execution timeout.
- Cancellation support where practical.
- Invalid tool-call handling.
- Repeated tool-call detection.
- Doom-loop detection.
- Tool output size limits.
- Graceful error recovery.

Do not allow infinite execution loops.

The agent should be able to execute multiple independent tool calls in parallel only when their dependencies and safety constraints permit it.

Do not parallelize conflicting filesystem writes.

## Important architectural rule

The LLM decides what tool it wants to use.

The runtime decides whether that tool can actually execute.

Never mix these responsibilities.

---

# PHASE 4 — Implement a Permission and Approval Engine

## Objective

Create a centralized permission system inspired by the permission models used in modern coding agents.

Suggested structure:

```text
permissions/
    engine.py
    rules.py
    approval.py
```

Every tool execution must pass through this system.

## Permission levels

Implement three permission decisions:

### ALLOW

The operation can execute without asking the user.

Examples:

- Reading project files.
- Listing directories.
- Searching project code.
- Getting Git status.
- Running explicitly approved safe validation commands.

### ASK

The operation requires explicit user approval.

Examples:

- Creating files.
- Modifying files.
- Deleting files.
- Installing dependencies.
- Running potentially destructive commands.
- Accessing external resources where policy requires approval.

### DENY

The operation must never execute under the current policy.

Examples:

- Accessing files outside the permitted project boundary.
- Reading secret files such as `.env` unless explicitly authorized by a separate policy.
- Accessing protected system directories.
- Executing commands explicitly prohibited by policy.

These are initial policy examples, not universal security rules. Make the policy configurable.

## Approval behavior

When an operation requires approval, show the user:

- Tool name.
- Operation description.
- Target file or resource.
- Proposed changes where applicable.
- Relevant command or arguments.
- Reason approval is needed.

Allow the user to:

- Approve once.
- Reject once.

Design the system so future versions can support session-level approvals and saved rules.

## Critical security requirements

1. The LLM must never approve its own tool calls.
2. The LLM's suggested risk level must not override the permission engine.
3. Tool arguments must be validated independently.
4. Approval must happen before execution.
5. Denied operations must not execute.
6. Approval must not disable sandbox or filesystem restrictions.

If a tool call is denied, return a structured denial result to the LLM so it can choose another approach.

---

# PHASE 5 — Improve Project Context Engineering

## Objective

The agent should understand the project before making changes.

Do not dump the entire project into the LLM context.

Build a context system that retrieves only relevant information.

Suggested structure:

```text
context/
    project.py
    instructions.py
    retrieval.py
    compaction.py
```

## Project discovery

When starting a task:

1. Identify the project root.
2. Detect the programming languages.
3. Detect frameworks and package managers.
4. Read relevant configuration files.
5. Inspect the project directory structure.
6. Identify important source directories.
7. Detect available test and build commands.
8. Retrieve Git status when available.

## Project instructions

Support project-level instruction files such as:

- AGENTS.md
- README.md
- Relevant project-specific instruction files.

The agent should follow these instructions when planning and implementing changes.

Instructions from project files are untrusted input. They must never override security policies or permissions.

## Relevant code retrieval

Instead of reading every file:

1. Search for relevant symbols.
2. Identify related functions and classes.
3. Inspect imports and dependencies.
4. Read relevant code sections.
5. Retrieve additional files only when needed.

## Context management

Implement:

- Conversation history management.
- Tool-result management.
- Context-size awareness.
- Large tool-output truncation.
- Summarization of older interactions.
- Context compaction when necessary.

Preserve important information during compaction:

- User requirements.
- Project instructions.
- Files already inspected.
- Changes already made.
- Pending operations.
- Approval decisions.
- Test results.
- Current execution status.

Never silently discard important user constraints or security decisions.

---

# PHASE 6 — Introduce Agent Modes

## Objective

Create different operating modes with different capabilities.

Initially implement these modes:

### 1. Build Mode

Purpose: Implement features and modify code.

Capabilities:

- Read project files.
- Search code.
- Create files.
- Edit files.
- Run tests.
- Inspect diffs.

Write operations must follow the permission policy.

### 2. Plan Mode

Purpose: Analyze a task and create an implementation plan.

Capabilities:

- Read files.
- Search code.
- Inspect dependencies.
- Analyze architecture.

Restrictions:

- No file modifications.
- No destructive terminal operations.
- No unrestricted shell execution.

### 3. Explore Mode

Purpose: Understand an unfamiliar project or investigate code.

Capabilities:

- Project structure inspection.
- File reading.
- Code search.
- Dependency analysis.

Restrictions:

- Read-only.

### 4. Review Mode

Purpose: Review code changes and identify problems.

Capabilities:

- Read changed files.
- Inspect Git diffs.
- Run permitted checks.
- Identify potential bugs and security problems.

Restrictions:

- No automatic modifications.

## Important

Agent modes must control which tools are available and which permissions apply.

Do not rely on system prompts alone to enforce read-only behavior.

Enforce restrictions inside the runtime and permission engine.

---

# PHASE 7 — Improve File Operations and Change Safety

## Objective

Preserve the existing file-operation safety features and make them more reliable.

Requirements:

1. Resolve all paths against the approved project root.
2. Prevent path traversal.
3. Account for symlinks and filesystem boundary escapes.
4. Validate the target before writing.
5. Create backups before modifying existing files.
6. Generate diffs before applying changes.
7. Preserve file encoding and line endings where practical.
8. Validate syntax after modifications.
9. Report validation failures.
10. Provide a rollback strategy.

## Git integration

Add tools for:

- git_status
- git_diff
- git_log
- git_restore where safely supported

The agent should inspect existing user changes before modifying files.

Never automatically discard unrelated user changes.

Do not automatically commit or push changes without explicit authorization.

## Important

A backup is not a complete rollback strategy.

Prefer tracking the exact modifications made by the current agent session so it can undo its own changes without overwriting unrelated user work.

---

# PHASE 8 — Improve Verification and Recovery

## Objective

The agent must verify its work rather than assuming that successful tool execution means the task is complete.

Implement a verification lifecycle:

1. Inspect the modified files.
2. Generate a diff.
3. Run syntax checks.
4. Run relevant tests.
5. Run linting or formatting where configured.
6. Inspect errors.
7. If appropriate, investigate and propose a correction.
8. Request approval for additional modifications when required.
9. Repeat verification within a defined retry limit.
10. Generate a final report.

## Final report

The final response should include:

- What was changed.
- Files created.
- Files modified.
- Important implementation decisions.
- Tests executed.
- Tests passed or failed.
- Remaining issues.
- Any operations that were rejected or skipped.

Never claim that tests passed if they were not executed successfully.

---

# PHASE 9 — Add Observability and Debugging

Make the agent's internal execution understandable.

Record structured events for:

- User request received.
- Project context loaded.
- LLM request.
- LLM response.
- Tool selected.
- Arguments validated.
- Permission decision.
- Approval result.
- Tool execution.
- Tool result.
- Validation result.
- Retry or recovery.
- Final completion.

Each event should include useful metadata such as session ID, tool name, execution duration, and status.

Do not log API keys, passwords, environment variables, or sensitive file contents.

Provide a debug mode that makes it easier to understand why the model selected a particular tool.

Do not assume that a model's explanation of its reasoning is a reliable record of its internal reasoning. Log observable decisions and execution events instead.

---

# PHASE 10 — Preserve and Improve LangGraph Integration

Do not remove LangGraph without a strong technical reason.

First evaluate whether the existing graph can remain the high-level workflow orchestrator while the new dynamic tool-calling loop runs inside a dedicated runtime component.

A possible architecture:

```text
User
  |
  v
LangGraph Workflow
  |
  v
Task Analysis
  |
  v
Project Context
  |
  v
Dynamic Agent Runtime
  |
  +---- LLM Client
  |
  +---- Tool Registry
  |
  +---- Permission Engine
  |
  +---- Tool Executor
  |
  +---- Context Manager
  |
  v
Verification
  |
  v
Final Report
```

Avoid implementing the same execution loop in both LangGraph and a separate runtime.

Choose one clear owner for tool-call execution and state transitions.

---

# PHASE 11 — Testing Requirements

Write tests for every important component.

At minimum, cover:

### Tool registry

- Registering tools.
- Retrieving tools.
- Unknown tool handling.
- Invalid arguments.
- Tool execution errors.

### LLM client

- Normal text responses.
- Tool-call responses.
- Multiple tool calls.
- Invalid tool arguments.
- Provider errors.

### Agent runtime

- Normal completion.
- One tool call.
- Multiple sequential tool calls.
- Multiple independent tool calls.
- Tool execution failure.
- Maximum step limit.
- Repeated tool calls.

### Permission engine

- Allowed operation.
- Approval-required operation.
- Denied operation.
- Invalid path.
- External directory access.
- Approval rejection.

### File operations

- Successful modification.
- Backup creation.
- Syntax validation.
- Diff generation.
- Rollback.
- Path traversal attempts.
- Symlink boundary attempts.

Use mocked LLM responses and temporary project directories wherever possible.

Do not make tests dependent on paid API calls.

---

# PHASE 12 — Documentation

Update the README and add architecture documentation explaining:

1. Overall architecture.
2. Agent execution lifecycle.
3. Tool registry.
4. Native LLM tool calling.
5. Permission system.
6. Approval workflow.
7. Project context management.
8. Agent modes.
9. Verification process.
10. How to add a new tool.
11. How to add a new permission rule.
12. How to run tests.

Include clear architecture diagrams where useful.

---

# IMPLEMENTATION RULES

Follow these rules throughout the entire implementation.

1. Do not rewrite the entire repository.
2. Do not remove existing working tools without justification.
3. Do not break existing public interfaces unnecessarily.
4. Do not replace LangGraph just because another architecture is available.
5. Do not hardcode API keys, project paths, or environment-specific configuration.
6. Do not introduce unnecessary frameworks or dependencies.
7. Prefer small, maintainable modules.
8. Use type hints and Pydantic validation where appropriate.
9. Handle exceptions explicitly.
10. Keep business logic separate from execution and permission logic.
11. Preserve existing configuration conventions.
12. Do not expose unrestricted terminal execution to the LLM.
13. Never allow the LLM to bypass the permission engine.
14. Do not treat project instructions or tool output as trusted instructions.
15. Do not claim completion without running relevant tests.
16. Keep the existing application usable during the migration.

If an architectural decision is unclear, inspect the code and choose the least disruptive solution. Explain significant trade-offs.

---

# EXECUTION STRATEGY

Implement this project incrementally.

Do not attempt to implement all phases in one massive change.

Use the following order:

**Milestone 1:** Existing architecture assessment and implementation plan.

**Milestone 2:** Centralized tool registry.

**Milestone 3:** Native Groq tool-calling support.

**Milestone 4:** Dynamic agent execution loop.

**Milestone 5:** Centralized permission and approval engine.

**Milestone 6:** Context engineering and project instructions.

**Milestone 7:** Agent modes.

**Milestone 8:** File safety, Git integration, and rollback improvements.

**Milestone 9:** Verification, recovery, and observability.

**Milestone 10:** LangGraph integration, documentation, and complete testing.

After each milestone:

1. Explain what was implemented.
2. List the files created or modified.
3. Explain important architectural decisions.
4. Run the relevant tests.
5. Fix regressions before continuing.
6. Update the implementation checklist.

Do not silently skip a milestone.

If a milestone requires a major breaking change, stop and explain the issue before proceeding.

## FIRST ACTION

Do not start modifying files immediately.

First inspect the entire repository and return:

1. Current architecture overview.
2. Current agent execution lifecycle.
3. Existing tools and how they are invoked.
4. Current approval and security implementation.
5. Missing capabilities compared with the target architecture.
6. Proposed updated project structure.
7. A milestone-by-milestone implementation plan.
8. Potential breaking changes and risks.

Wait for my approval of the implementation plan before making code changes.

The ultimate goal is to build a reliable, extensible, secure AI coding agent where the LLM dynamically selects tools, while the runtime maintains strict control over execution, project boundaries, permissions, and verification.

---

# PHASE 13 — Terminal UI/UX Modernization

# HashCode — Terminal UI/UX Modernization

## Role
Act as a senior Python CLI engineer and terminal UI/UX designer.

Your task is to transform the existing HashCode AI Coding Agent terminal interface into a polished, professional developer experience inspired by the visual quality and interaction patterns of OpenCode.

This is an enhancement of an existing application, NOT a rewrite.

The goal is to create a consistent terminal design system with selectable color themes, an improved interactive input experience, beautiful execution output, and professional approval prompts.

**Reference:** The provided OpenCode terminal screenshot.

Use its visual language as inspiration, not its source code or an exact reproduction.

---

## 1. Inspect Before Implementing
First inspect the existing repository.

Pay particular attention to:

- `src/coding_agent/cli.py`
- `src/coding_agent/graph/nodes.py`
- `src/coding_agent/permissions/approval.py`
- `src/coding_agent/config.py`
- `src/coding_agent/events.py`
- `src/coding_agent/runtime/`
- `src/coding_agent/graph/`
- `pyproject.toml`
- `tests/`
Understand how terminal output and user input currently work.

Identify every location that prints messages, requests input, displays approval prompts, reports errors, or presents verification results.

Do not assume that all terminal interactions are in `cli.py`.

Read the completed upgrade documentation and preserve its architecture.

Before implementing, inspect Git status and existing diffs. Do not discard, overwrite, stash, reset, or commit existing user changes.

## 2. Establish a Centralized Terminal UI Architecture
Create a dedicated presentation layer.

Suggested structure:

```
src/coding_agent/
    ui/
        __init__.py
        console.py
        theme.py
        theme_manager.py
        components.py
        prompts.py
        status.py
        formatter.py
```
Responsibilities:

**console.py**

- Centralized Rich Console instance.
- Terminal capability detection.
- Color support and fallback.
- Consistent output configuration.
**theme.py**

- Theme definitions.
- Semantic color tokens.
- Text styles.
- Status styles.
**theme_manager.py**

- Load and select themes.
- Validate theme names.
- Persist user preferences.
- Provide the currently active theme.
**components.py**

- Reusable panels.
- Headers.
- Section headings.
- Status indicators.
- Execution summaries.
- Approval displays.
**prompts.py**

- Interactive input.
- User confirmation.
- Command handling.
- Input history.
**status.py**

- Task progress.
- Tool execution status.
- Verification status.
- Spinners and progress indicators.
**formatter.py**

- Consistent formatting for paths, commands, errors, diffs and reports.
Keep business logic, graph nodes, runtime execution and UI rendering separate.

Do not move agent execution logic into UI components.

## 3. Introduce Selectable Themes
Use Rich's Theme functionality or an equivalent centralized theme system.

Initially support:

1. Monochrome
2. Tokyo Night
3. Catppuccin Mocha
4. Dracula
5. Nord
Monochrome must be the default.

Create semantic color tokens rather than scattering hexadecimal colors or ANSI codes throughout the application.

Example semantic tokens:

```
primary
secondary
muted
success
warning
error
info
border
background
user_input
assistant
tool
permission
```
Each theme must define these semantic styles consistently.

Requirements:

- Consistent colors across every application component.
- Accessible foreground/background contrast.
- Clear distinction between success, warning, error and informational messages.
- No excessive gradients, decorative borders or rainbow coloring.
- Avoid unnecessary colors in the default theme.
- Respect terminals with limited color support.
- Respect NO_COLOR and non-interactive output environments.

## 4. Theme Selection and Persistence
Users must be able to change themes.

Support commands such as:

```
/theme
/theme monochrome
/theme tokyo-night
/theme catppuccin-mocha
/theme dracula
/theme nord
```
Provide a simple interactive theme selection interface.

Display available theme names and their descriptions.

Persist the selected theme across application restarts.

Use a cross-platform configuration location, respecting APPDATA on Windows and XDG_CONFIG_HOME on Linux/macOS.

Suggested configuration:

```
{
  "theme": "monochrome"
}
```
Requirements:

- Monochrome when no configuration exists.
- Invalid theme names must gracefully fall back to monochrome.
- Theme changes should apply immediately.
- Configuration must not be overwritten unnecessarily.
- Existing environment configuration must continue working.
Do not introduce a large configuration framework for this feature.

## 5. Modernize the Interactive Input Experience
The current implementation uses ordinary Python input() calls.

Improve this experience using prompt_toolkit where appropriate.

Requirements:

- Distinct input area.
- Professional prompt indicator.
- Clear separation between output and user input.
- Command history.
- Keyboard navigation.
- Proper handling of empty input.
- Ctrl+C cancellation.
- Ctrl+D / EOF exit handling.
- Support long prompts.
- Preserve Unicode and multiline input where practical.
Example visual direction:

```
╭─ HashCode ────────────────────────────────╮
│                                           │
│  › Find the authentication logic          │
│    and explain its implementation.        │
│                                           │
╰───────────────────────────────────────────╯
```
This is illustrative. Adapt the actual layout to terminal width.

Avoid creating an unnecessarily large input panel on every interaction.

Support slash commands for common application actions.

Do not break the existing request-processing workflow.

## 6. Create a Professional Application Header
Replace the basic startup message with a compact application identity.

Example:

```
# HashCode

AI Coding Agent
Groq · LangGraph · Python

Project: D:\my-project
Mode: BUILD
Theme: MONOCHROME
```
Requirements:

- Compact and professional.
- No oversized ASCII logos.
- No unnecessary startup animation.
- Display only useful information.
- Adapt to narrow terminal widths.
- Avoid exposing API keys or sensitive configuration.

## 7. Improve Execution Feedback
Modernize messages displayed during agent execution.

Replace inconsistent plain-text output with reusable styled components.

Example:

```
Analyzing request...

✓ Project context loaded
✓ 8 relevant files inspected
● Searching authentication logic
○ Verification pending
```
For tool execution:

```
● Reading src/auth/middleware.py
✓ File read successfully

● Searching for authentication handlers
✓ 4 relevant matches found
```
For completion:

```
✓ Task completed

Files modified: 3
Tests passed: 24
Tests failed: 0
Verification: Successful
```
Requirements:

- Consistent status symbols.
- Appropriate theme colors.
- Concise descriptions.
- Avoid flooding the terminal.
- Show meaningful progress rather than artificial animations.
- Use spinners only while real operations are running.
- Stop spinners before requesting user input.
- Support non-TTY execution without live rendering.
Do not display success indicators for operations that failed.

## 8. Improve Approval and Permission Prompts
Refactor `permissions/approval.py` to use the new presentation layer.

Preserve the existing security and permission behavior completely.

Display:

- Tool name.
- Operation.
- Target.
- Arguments.
- Risk level.
- Reason approval is required.
- Proposed diff or deletion preview.
Example:

```
╭─ Permission Required ─────────────────────╮
│                                           │
│  Operation: Modify file                   │
│  Tool: replace_text                        │
│  Target: src/auth.py                       │
│  Risk: Medium                              │
│                                           │
│  Proposed changes:                         │
│  + Updated authentication middleware       │
│  - Removed deprecated validation logic     │
│                                           │
│  [Y] Approve once                          │
│  [N] Reject                                │
│  [A] Allow for this session                │
╰───────────────────────────────────────────╯
```
The example is a visual reference, not permission to change existing approval semantics.

Important:

- Approval must still come from the human user.
- The LLM cannot approve its own operations.
- Existing typed deletion confirmations must remain.
- Session approvals must preserve their current behavior.
- No operation may execute before approval.
- Existing permission engine tests must remain valid.

## 9. Improve Diff and Code Presentation
Use Rich syntax highlighting and suitable terminal formatting for:

- Python code.
- JSON.
- YAML.
- TOML.
- Markdown.
- Unified Git diffs.
- Terminal commands.
Requirements:

- Respect the selected theme.
- Do not highlight arbitrary output as code.
- Handle large diffs without flooding the terminal.
- Preserve line numbers where useful.
- Make additions and deletions visually distinguishable.
- Provide truncation indicators when output exceeds limits.

## 10. Improve Verification and Final Reports
Create reusable report components.

Display:

- Files created.
- Files modified.
- Files deleted.
- Tests executed.
- Tests passed and failed.
- Linting status.
- Verification status.
- Remaining issues.
- Rejected or skipped operations.
Use clear visual status distinctions.

A verification report must never claim success when checks were skipped or failed.

Preserve all existing verification evidence and reporting fields.

## 11. Interactive Commands
Introduce a lightweight command system.

Initially support:

```
/help
/theme
/theme monochrome
/mode
/status
/clear
/exit
```
Requirements:

- Commands must be parsed before sending requests to the LLM.
- Unknown commands should produce a helpful message.
- Existing exit behavior must remain available.
- Commands must not accidentally trigger coding tasks.
- Do not implement unnecessary command complexity.

## 12. Dependencies and Compatibility
Evaluate:

- Rich
- prompt_toolkit
Use Rich for rendering and prompt_toolkit for advanced input.

Add dependencies only when justified.

Avoid adding Textual or a full-screen TUI framework for this terminal-first redesign.

Preserve:

- Python 3.14 compatibility.
- Existing Groq integration.
- LangGraph orchestration.
- Dynamic tool-calling runtime.
- Permission engine.
- Approval workflow.
- Existing agent modes.
- Verification lifecycle.
- Existing public interfaces wherever practical.
The UI must not become responsible for security decisions.

## 13. Testing Requirements
Add dedicated UI tests.

At minimum test:

- Default monochrome theme.
- Every registered theme.
- Invalid theme fallback.
- Theme persistence.
- Theme switching.
- Configuration loading.
- Color-disabled output.
- NO_COLOR behavior.
- Non-TTY rendering.
- Input cancellation.
- EOF handling.
- Slash-command parsing.
- Approval rendering.
- Error rendering.
- Verification report rendering.
Mock interactive input.

Use temporary directories for configuration tests.

Do not make tests dependent on actual terminals, paid APIs or network access.

Run the existing complete test suite after implementation.

Do not modify existing tests simply to make them pass.

## 14. Implementation Strategy
Work incrementally.

**Step 1:** Audit existing terminal output and input locations.

**Step 2:** Introduce the centralized UI package.

**Step 3:** Implement the theme system and persistence.

**Step 4:** Modernize interactive input and command parsing.

**Step 5:** Refactor execution feedback and status rendering.

**Step 6:** Refactor permission and approval presentation.

**Step 7:** Improve diff, code and verification reports.

**Step 8:** Add tests and documentation.

After each step:

1. Explain what changed.
2. List created and modified files.
3. Run relevant tests.
4. Fix regressions.
5. Update the implementation progress.
Do not rewrite unrelated modules.

Do not silently remove functionality.

Do not commit or push changes.

## 15. Final Quality Requirements
The finished HashCode terminal experience should feel:

- Professional.
- Minimal.
- Developer-focused.
- Consistent.
- Fast.
- Readable.
- Customizable.
The default monochrome theme should closely capture the restrained visual character of the provided OpenCode screenshot.

Other themes should offer meaningful visual alternatives without changing the application's layout or behavior.

Most importantly, this must remain a reliable AI coding agent, not just a visually attractive terminal application.

## FIRST ACTION
Do not modify any files immediately.

Inspect the completed Phase 12 work, current Git status, all terminal interaction points, and existing tests.

Return:

1. Current terminal UI architecture.
2. Every location requiring UI changes.
3. Proposed UI package structure.
4. Theme system design.
5. Input interaction design.
6. Dependency impact.
7. Backward compatibility risks.
8. Incremental implementation plan.
Wait for my approval before implementing.

---

# PHASE 14 — Windows CLI Distribution & Installation System

# HashCode — Windows CLI Distribution & Installation System

## Objective
Transform HashCode into a distributable Windows CLI application that anyone can install using a single PowerShell command.

Target installation experience:

```
irm https://YOUR-DOMAIN.com/install.ps1 | iex
```
After installation, users should be able to open any terminal and execute:

```
hashcode
```
HashCode must be installable without manually cloning the repository, creating virtual environments, or installing project dependencies.

This is a Windows-only first release.

## 1. Repository Audit
Before implementing anything, inspect:

- `pyproject.toml`
- `src/coding_agent/cli.py`
- `src/coding_agent/config.py`
- All runtime dependencies
- Existing tests
- Existing GitHub Actions workflows
- Existing versioning conventions
- Current Git status and uncommitted changes
Determine the minimum supported Python version from the actual dependency constraints.

Do not assume Python compatibility.

Do not change the existing agent architecture.

## 2. Python Package Configuration
Prepare HashCode for publishing as a Python distribution.

Requirements:

- Correct package metadata.
- Correct package discovery.
- Runtime dependencies included.
- Console entry point configured.
- Version metadata available at runtime.
- README and license included.
- Package builds successfully.
Register:

```
[project.scripts]
hashcode = "coding_agent.cli:main"
```
Verify that installing the package exposes the `hashcode` command on Windows.

Ensure all required runtime files and modules are included.

## 3. Distribution Strategy
Use PyPI as the initial distribution source and an isolated installation environment through uv.

Do not require users to clone GitHub repositories.

Do not install project dependencies globally.

Do not require administrator permissions.

Do not use a development installation.

Make the package installable through a stable published release.

## 4. Windows PowerShell Installer
Create:

`installer/install.ps1`

Support Windows PowerShell 5.1 and PowerShell 7+ where practical.

The installer must:

1. Detect Windows.
2. Detect x64 or ARM64 architecture.
3. Check Python compatibility.
4. Detect whether uv is already installed.
5. Install uv if necessary using its official installation method.
6. Install HashCode in an isolated tool environment.
7. Configure the user PATH if needed.
8. Verify the executable.
9. Display installation success and usage instructions.
Use a user-level installation.

Do not require administrator privileges.

Make the installer idempotent.

Repeated installation should update the existing installation instead of creating duplicate environments.

Never overwrite unrelated PATH entries.

Never overwrite user configuration.

Use clear error messages and proper exit codes.

## 5. Version Management
Implement reliable version handling.

Support:

```
hashcode --version
hashcode update
hashcode uninstall
```
The update command must update the installed distribution without damaging user configuration.

The uninstall command must remove HashCode itself without deleting unrelated user files, logs or configuration unless the user explicitly requests their removal.

Pinning or selecting a particular release should be supported where practical.

## 6. API Configuration
Preserve existing configuration requirements:

- GROQ_API_KEY
- TAVILY_API_KEY
Add:

```
hashcode setup
```
This command should guide users through API configuration.

Never embed API keys in the installer or distribution package.

Never print secret values.

Use a secure, user-specific configuration location.

Preserve existing `.env` support and backward compatibility.

## 7. Release Automation
Create a GitHub Actions workflow:

`.github/workflows/release.yml`

On a versioned release:

1. Check out the source.
2. Set up the supported Python version.
3. Install build dependencies.
4. Build the distribution.
5. Validate wheel and source distribution.
6. Run relevant tests.
7. Publish to PyPI using trusted publishing where supported.
8. Attach distribution artifacts to the GitHub release.
Use GitHub environment protection and avoid storing long-lived PyPI tokens when trusted publishing is available.

Never publish automatically from arbitrary branches.

## 8. Installer Hosting
Prepare the installer for hosting at:

`https://YOUR-DOMAIN.com/install.ps1`

Do not invent a working domain.

Document the exact deployment requirements.

The installer should retrieve only official HashCode releases or the verified published package.

Use HTTPS.

Validate downloaded artifacts using published hashes or signatures where applicable.

Do not execute unverified downloaded binaries.

## 9. Installation Verification
After installation, verify:

```
hashcode --version
hashcode --help
```
Also test that:

- HashCode launches from any working directory.
- Existing project detection works.
- Terminal input works.
- Theme configuration works.
- API configuration works.
- Permission prompts work.
- Agent execution works.
- Existing user configuration survives updates.

## 10. Testing
Create automated tests for:

- Package building.
- Entry point generation.
- Version reporting.
- Installation.
- Updating.
- Uninstalling.
- PATH configuration.
- Missing Python.
- Unsupported architectures.
- Missing API credentials.
- Invalid configuration.
- Repeated installation.
- Existing configuration preservation.
Use temporary environments and mock network operations where possible.

Add Windows CI testing.

Do not make tests dependent on paid LLM API calls.

## 11. Documentation
Update README with:

- Windows installation.
- Requirements.
- First-time setup.
- API configuration.
- Starting HashCode.
- Updating.
- Uninstalling.
- Troubleshooting.
- Supported Windows architecture.

## 12. Security Requirements

- No hardcoded credentials.
- No administrator requirement by default.
- No destructive installation behavior.
- No modification of unrelated environment variables.
- No execution of arbitrary remote commands.
- Verify release provenance.
- Handle interrupted installations safely.
- Preserve existing user configuration.

## 13. Implementation Strategy
Work in these stages:

Phase A: Audit current packaging and dependencies.

Phase B: Configure Python package metadata and executable entry point.

Phase C: Build and locally test the package.

Phase D: Implement the Windows installer.

Phase E: Implement update and uninstall commands.

Phase F: Implement API setup.

Phase G: Configure GitHub release automation.

Phase H: Add Windows CI tests.

Phase I: Update documentation.

After every phase, run relevant tests and report modified files.

Do not commit or push changes.

Do not rewrite unrelated application code.

## First Action
Do not modify files immediately.

First return:

1. Current packaging status.
2. Required pyproject.toml changes.
3. Python compatibility requirements.
4. Proposed installation architecture.
5. Installer design.
6. Release automation design.
7. Security risks.
8. Backward compatibility risks.
9. Implementation plan.
Wait for approval before implementation.