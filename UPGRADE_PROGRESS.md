# Upgrade Progress Tracker

> **Purpose:** This file tracks the implementation status of the upgrade plan in
> [`upgrades.md`](upgrades.md) ("Upgrade My Existing AI Coding Agent into a
> Dynamic Tool-Calling Coding Agent"). Any AI agent (or human) picking up this
> work should read this file first, find the first **pending** step, implement
> **only that step**, update this file, run the tests, and stop.
>
> **Rule:** One step per session. Do not rush ahead. Preserve working
> functionality; run `uv run python -m unittest discover -s tests` after every
> step and keep the suite green.

## How to resume

1. Read this file top-to-bottom.
2. Find the first step marked `pending` (or `in_progress` if a previous agent
   stopped mid-step — inspect `git status` / `git diff` to see partial work).
3. Implement that step only, following the requirements in `upgrades.md`.
4. Update the status table below and append a dated entry to the log.
5. Run the full test suite; fix regressions before stopping.

## Status legend

- `done` — implemented, tested, documented
- `in_progress` — started, not finished (check `git diff` for partial work)
- `pending` — not started
- `partial` — a foundation exists from earlier work but the step's full
  requirements are not yet met (see notes)

## Status table

| # | Step (from upgrades.md) | Status | Notes |
|---|---|---|---|
| 1 | §1 Your Role | done | Role/context only; no code. |
| 2 | §2 First: Understand the Existing Project | done | Assessment complete: `docs/architecture-assessment.md` (structure, graph/nodes, state flow, LLM client, all tool modules, approval, safeguards, retry/tests, 14 weaknesses W1–W14 mapped to phases). Baseline: 61 tests passing. |
| 3 | §3 Main Objective (dynamic tool-calling vision) | done | Implemented `runtime/` (`agent_loop.py`, `tool_executor.py`, `session.py`): the LLM proposes calls; the runtime validates names/arguments, enforces the project boundary and allow/ask/deny permissions, shows approvals with arguments/diffs/previews, executes authorized tools, returns normalized results, and loops with safeguards. Wired into LangGraph `agent_loop` with the curated 10-tool starter set; loop-applied changes route to validation, otherwise the classic proposal flow is the fallback. 90 tests passing. |
| 4 | Phase 1 — Centralized Tool Registry | done | All 25 tools have unique names, descriptions, typed JSON schemas, handlers, permission categories, risk classifications, functional categories, and approval stages. Added duplicate/definition validation, schema argument validation, curated `STARTER_TOOL_NAMES` (10), category filtering (`openai_tools(categories=...)`), category-prefixed tool descriptions, and a category-grouped catalog for the LLM prompt. Normalized results now live in the registry (`normalize_tool_result`, `tool_error_result`, `truncate_tool_result`, `ToolRegistry.execute`) and contain unknown tools, malformed arguments, handler errors, and truncation. Shared path helpers remove the triplicated `_resolve_path` logic. 107 tests passing. |
| 5 | Phase 2 — Native LLM Tool Calling | done | `LLMClient.chat_with_tools` sends Groq/OpenAI-compatible function definitions with `tool_choice="auto"` and supports model configuration overrides (`model`, `temperature`, `max_tokens`). It parses tool calls into `{id, name, arguments(dict), raw_arguments, parse_error, validation_errors, valid, error_type}`, validates malformed JSON, unknown/unoffered tools, and arguments against offered/registered schemas, and returns a normalized `{content, tool_calls, finish_reason, has_tool_calls}` response without executing tools or checking permissions. `chat` and `structured_chat` are preserved. 123 tests passing. |
| 6 | Phase 3 — Dynamic Agent Execution Loop | done | Dedicated `runtime/agent_loop.py`, `tool_executor.py`, `session.py` with the full lifecycle. Writes/commands go through permissions; denials are structured. Safeguards: max steps, max tool calls per turn, repeated-call/doom-loop detection, read-only timeout, cancellation hook, output-size limits, parallel read-only calls. Wired into the graph (`agent_loop` → `validate_changes` when changes were applied, else `propose_solution`). 90 tests passing. |
| 7 | Phase 4 — Permission and Approval Engine | done | Replaced `permissions.py` with `permissions/` (`rules.py`, `engine.py`, `approval.py`, `__init__.py`) while preserving legacy imports. Central `PermissionEngine` returns structured `allow`/`ask`/`deny` decisions with rule/reason; hard security checks (project boundary, secret files, protected paths, dangerous commands) run first and cannot be overridden by mode, overrides, saved rules, session approvals, or LLM-supplied risk. Configurable `PermissionRules` (secret policy, protected dirs, command risk classes, safe validation commands, per-tool overrides, JSON `PermissionRuleStore`); env vars `CODING_AGENT_SECRET_FILE_POLICY` and `CODING_AGENT_PERMISSION_RULES_PATH`. One `ApprovalManager` prompt shows tool, description, operation, target, arguments/command, risk, reason, diff/deletion preview; supports yes/no/always + typed deletion confirmations. Runtime executes every tool call through the engine and returns structured denials; graph `request_approval` validates arguments and records receipts, `apply_changes` re-evaluates permissions and refuses missing receipts or denied ops. Added `tests/test_permission_engine.py` (17 tests). 140 tests passing. |
| 8 | Phase 5 — Project Context Engineering | done | Replaced `context.py` with `context/` (`project.py`, `instructions.py`, `retrieval.py`, `compaction.py`, `__init__.py`) preserving old imports. Project discovery detects root, languages, frameworks, package managers, config files, structure, important directories, test/build commands, and read-only Git status. Instructions support AGENTS/CLAUDE/.cursorrules/Copilot/README and are explicitly untrusted (never override security). Retrieval extracts request symbols/paths, returns small code sections + definitions/imports and follows local dependencies instead of reading every file. `@mentions` are bounded to the project and skip secret files. Compaction tracks token usage, bounds tool outputs, and summarizes older runtime turns while preserving system prompt, original request, recent turns, user constraints, inspected/changed files, pending operations, approvals, tests, and execution status. Graph stores a typed project profile, retrieved code, inspected files, context tokens, and compaction count; prompts include discovery/retrieval; final report/events log context size. Added `tests/test_context_engineering.py` (13 tests). 153 tests passing. |
| 9 | Phase 6 — Agent Modes (Build/Plan/Explore/Review) | done | Added `modes.py` with `build`, `plan`, `explore`, and `review` agent modes (separate from `ask`/`auto`/`readonly` permission modes). Each mode defines its model-facing tool surface, allowed permissions/capabilities, execution scope, and prompt guidance. Build keeps the 10-tool starter set and existing permission/approval behavior; Plan/Explore use read-only/static-check tools and deny all writes/destructive actions/execution; Review allows read-only tools plus `run_tests` and safe validation commands (`git status`/`diff`/`log`/`show`/`branch`, tests, linters, type checks). Enforced in `PermissionEngine`/`PermissionPolicy` (rule `agent_mode`, before overrides/session/saved rules), again in the runtime executor (structured `mode_restricted` denial) with offered-tool filtering in `run_agent_loop` and `AgentSession.agent_mode`, and in the graph: non-build modes skip the approval prompt, route around `request_approval`/`apply_changes`, refuse edit generation/application, preserve the mode across tasks, and report mode output. Added `CODING_AGENT_MODE`, CLI initial state, and `AgentState.agent_mode`. Added `tests/test_agent_modes.py` (25 tests). 178 tests passing. |
| 10 | Phase 7 — File Operations & Change Safety + Git tools | done | Added strict approved-root path resolution with traversal and symlink/junction escape rejection (`tools/path_utils.py`), encoding/BOM/newline-preserving atomic I/O (`tools/text_io.py`), numbered backups, pre-write diffs, pre/post syntax validation with byte-exact restore on failure (`tools/edit_ops.py`), and a session `ChangeJournal` (`tools/change_tracker.py`) with conflict-aware reverse rollback and partial-apply-batch rollback. Final reports list validation errors, tracked changes, and rollback strategy. Added read-only `git_status`/`git_diff`/`git_log` and approval-gated session-verified `git_restore` (`tools/git_ops.py`); starter set is now 13 tools including Git inspection; runtime requires Git inspection before mutating a dirty repo; never auto-commits/pushes/discards unrelated changes. Added `tests/test_file_safety.py` (17 tests) and `tests/test_git_ops.py` (14 tests). 209 tests passing (2 skipped: file symlink privilege unavailable). |
| 11 | Phase 8 — Verification and Recovery lifecycle | done | Added `verification.py` implementing the lifecycle: inspect modified files, diff from the session change journal, syntax checks, relevant tests (or direct execution when no suite exists), explicitly configured lint/format checks, and error aggregation. State stores structured evidence (`verification_steps`, `verification_diff`, `tests_executed`, `tests_status`, `lint_status`, `lint_results`); tests/lint are only reported passed when actually executed successfully. Failed verification feeds errors/steps/diff into the correction prompt, increments a bounded retry counter, and routes new modifications through approval. Final report covers changed/created/modified/deleted files, verification, tests executed and passed/failed, lint, decisions, remaining issues, and rejected/skipped operations. Added `tests/test_verification.py` (17 tests). 226 tests passing. |
| 12 | Phase 9 - Add Observability and Debugging | done | Session-scoped structured events with `session_id`, recursive secret redaction (secret-named fields, API-key patterns, known config keys), value truncation, and `CODING_AGENT_DEBUG`-gated `debug.*` events. Lifecycle covered: `user_request`, `project_context_loaded`, `llm_request`/`llm_response`/`llm_error`, `tool_selected`, `arguments_validated`, `permission_decision`, `approval_result`, `tool_execution`, `tool_result`, `verification_result`, `retry`/`retry_exhausted`, `final_report`/`final_completion`. Debug mode logs observable decision inputs (tool surface, selected tool, argument keys, content-free previews, permission inputs/outcome) instead of claimed model reasoning. Added `tests/test_observability.py` (8 tests). 234 tests passing. |
| 13 | Phase 10 - Preserve and Improve LangGraph Integration | done | Evaluated and retained LangGraph as the high-level workflow orchestrator. Documented explicit ownership: `graph/` owns state transitions/routing, `runtime/agent_loop.py` owns the LLM-tool loop, `runtime/tool_executor.py` owns tool-call validation/permission/approval/execution, and `tools/` owns tool implementations via `ToolRegistry.execute`. Removed duplicated/dead transition code (always-identical `route_after_analyze` branch replaced by a direct edge; unused `retry_or_finish` deleted). Added `tests/test_architecture.py` (8 tests) enforcing that the runtime imports neither the graph nor LangGraph, LangGraph is confined to `graph/builder.py`, the graph has one runtime entry point, and `chat_with_tools`/`execute_tool_calls` have single production call sites. 242 tests passing. |
| 14 | Phase 11 - Testing Requirements | done | Audited the 242-test suite against every required area (tool registry, LLM client, agent runtime, permission engine, file operations) and filled the identified gaps: explicit tool retrieval/unknown lookup, LLM multiple-tool-call normalization, LLM provider-error propagation, sequential tool calls across turns, and runtime recovery after tool execution failure. All tests use mocked LLM responses and temporary project directories; none depend on paid API calls. 247 tests passing. |
| 15 | Phase 12 - Documentation | done | Added `docs/architecture.md` covering overall architecture, the graph execution lifecycle, tool registry, native LLM tool calling, permission system, approval workflow, project context, agent modes, verification/recovery, and how to add a tool or permission rule and run tests, with Mermaid diagrams throughout. Updated the README with a documentation link, quick extension recipes, per-module test command, and the docs directory in the project tree; updated the architecture assessment. Documentation only - 247 tests remain passing. |
| 16 | Phase 13 - Terminal UI/UX Modernization | done | Added a centralized `ui/` presentation package with semantic themes (monochrome default plus Tokyo Night, Catppuccin Mocha, Dracula, Nord), persistent config, Rich console/report/approval/diff formatting, and prompt_toolkit multiline history input with a non-TTY fallback. Added local `/help`, `/theme`, `/mode`, `/status`, `/clear`, and `/exit` commands; routed graph status output through Rich and retained the permission engine and typed deletion confirmations. Added focused UI tests and documented terminal commands/preferences. Full test suite and compile checks passed (see latest entry). |
| 17 | Phase 14 — Windows CLI Distribution & Installation System | done | Prepared `hashcode-cli` for PyPI (Python >=3.14, MIT, runtime deps, `hashcode = coding_agent.cli:main` plus legacy `coding-agent`, packaged `assets/hashcode.svg`, README/license, `version.py` with installed metadata lookup, `paths.py` user config/log paths). Added `installer/install.ps1` (Windows PowerShell 5.1+/7+, Windows/x64/ARM64 checks, Python 3.14+ detection, official `uv` download with published SHA-256 verification, isolated `uv tool install`, safe idempotent user PATH merge preserving unrelated entries, executable verification, clear file-mode exit codes and non-exiting `irm | iex` errors). Added `hashcode setup` (hidden validated input, atomic private `%APPDATA%/hashcode/config.env`, preserves `.env` and precedence, never prints secrets), `hashcode update` (official PyPI index, index-env scrubbing, version pinning, deferred self-update in active uv tool env), and `hashcode uninstall` (config preserved by default, `--purge-config` removes only HashCode-owned files, deferred cleanup). Added `.github/workflows/ci.yml`, `.github/workflows/release.yml` (published GitHub Release only; tag/version validation, tests, build/validate wheel+sdist, PyPI trusted publishing in protected `pypi` environment, release asset attachment), and `scripts/validate_dist.py`. Added `tests/test_distribution.py` (35), `tests/test_packaging.py` (6, isolated `uv tool` install/reinstall/uninstall and artifact validation), and `tests/test_installer.py` (13, PowerShell parser/library/flow and top-level error/exit-code tests). Updated README with Windows installation, `YOUR-DOMAIN.com` hosting/deployment requirements, setup/config precedence, commands, update/uninstall behavior, architecture support, troubleshooting, security, testing, and release process. Full suite: **329 tests, 2 skipped** (symlink privilege), `compileall`, Black, `uv build`, and `scripts/validate_dist.py` passed. |

## Baseline (state before this tracker was created)

The previous session (before `upgrades.md` was introduced) already delivered a
first upgrade pass. Verified by reading the source and running the suite
(61 tests, all passing at tracker creation):

- Tool registry with schemas/risk/dispatch — `src/coding_agent/tools/registry.py`
- Permission policy with modes + dangerous-command denylist — `src/coding_agent/permissions.py`
- Context assembly (instructions + `@mentions` + budget) — `src/coding_agent/context.py`
- Structured JSONL events — `src/coding_agent/events.py` (`events.jsonl`)
- LLM retry with backoff + `chat_with_tools` — `src/coding_agent/llm.py`
- Bounded read-only `agent_loop` LangGraph node — `src/coding_agent/graph/nodes.py`
- Approval-gated deletion (file/folder/project) with previews and backups
- LangGraph `MemorySaver` checkpointer; CLI `thread_id`
- Tests: `tests/test_registry.py`, `tests/test_permissions.py`,
  `tests/test_context.py`, `tests/test_agent_loop.py`, `tests/test_delete_path.py`

These map to the `partial` rows above: foundations exist, but each phase in
`upgrades.md` has additional requirements not yet met. Do not redo the
foundations; close the listed gaps.

## Session log

### 2026-12-14 — Step 2 (§2 Understand the Existing Project) started

- Read `upgrades.md` in full (562 lines).
- Created this tracker (`UPGRADE_PROGRESS.md`).
- Began the architecture assessment (§2 items 1–10) → `docs/architecture-assessment.md`.
- No production code changed in this step.

### 2026-12-14 — Step 2 (§2) completed

- Verified all 10 §2 items against source: directory structure, README/docs,
  graph builder + all 12 nodes, `AgentState` flow, `LLMClient` Groq handling,
  every tool module's I/O, approval mechanism, file safeguards
  (path validation/backups/syntax), error handling/retry/tests.
- Wrote `docs/architecture-assessment.md` with 14 weaknesses (W1–W14), each
  mapped to the phase that fixes it. Key findings: `_resolve_path` triplicated,
  `nodes.py` god module (~1100 lines), no normalized tool-result envelope, no
  schema argument validation, all 16 read-only tools exposed to the LLM,
  denials not structured for the LLM, no Git tools, no agent modes.
- Baseline re-confirmed: 61 tests passing. No production code changed.
- **Next step: §3 / Phase 1 — Centralized Tool Registry hardening**
  (categories + curated starter set, schema validation, result envelope).

### 2026-12-14 — Step 3 (§3 Main Objective) completed

- Implemented the dynamic tool-calling runtime:
  - `src/coding_agent/runtime/agent_loop.py` — bounded LLM ↔ tool
    conversation loop; handles normal answers, one/multiple tool calls,
    max calls/turn, repeated-call/doom-loop detection, cancellation, and
    output-size limits.
  - `src/coding_agent/runtime/tool_executor.py` — parses/validates tool
    names and JSON arguments against registry schemas, enforces the project
    path boundary, classifies calls through the permission engine, shows
    approvals (tool, arguments, diff, deletion preview), executes authorized
    tools, and returns a normalized result envelope.
  - `src/coding_agent/runtime/session.py` — per-run conversation, counters,
    repeated-call signatures, and modified/deleted tracking.
- Hardened the registry: `validate_tool_arguments`, `STARTER_TOOL_NAMES`
  (curated 10), `openai_tools(names=...)`, and validation inside `dispatch`.
- Permission prompts now show the tool description, full arguments, and a
  diff for file writes. Path arguments resolving outside the project are
  denied before execution, and command tools default to the project working
  directory.
- Wired `nodes.agent_loop` to the runtime. Non-error requests now enter the
  dynamic loop; loop-applied changes route to `validate_changes`, otherwise
  `propose_solution` remains the fallback. LLM/provider failures still fall
  back safely.
- Added `tests/test_runtime.py` (29 tests) covering schema validation,
  argument parsing, executor permissions, path-traversal denial, read/write
  approvals, parallel read calls, multiple calls, max steps, repeated-call
  detection, output truncation, cancellation, and provider errors.
- Updated `README.md` and `.env.example` for the runtime, starter set,
  safeguards, and optional tuning variables.
- Tests: `uv run python -m unittest discover -s tests` → **90 passing**
  (61 existing + 29 new). `compileall` clean.
- **Next step: close remaining Phase 1 gaps** (tool categories /
  category-based grouping, registry-level result envelope), then Phase 2
  client-side validation if still required.

### 2026-12-14 — Step 4 (Phase 1) completed

- Completed the centralized tool registry against Phase 1 requirements 1–10:
  - Every `ToolSpec` now carries a unique name, description, typed JSON
    schema, handler, permission category, risk classification, functional
    category, and optional approval stage/operation. Registration rejects
    duplicate names; invalid definitions fail early.
  - Added functional categories (`project`, `files`, `search`, `editing`,
    `validation`, `execution`, `web`, `deletion`) with `by_category()`,
    `grouped()`, `catalog_text()`, and category filtering through
    `openai_tools(categories=...)`. OpenAI/Groq tool descriptions are
    category-prefixed, and the dynamic-loop prompt includes a grouped catalog
    so the model can choose a category before a tool.
  - Preserved the curated 10-tool starter set and kept destructive tools out
    of the LLM-facing starter surface.
  - Moved result normalization into the registry:
    `normalize_tool_result`, `tool_error_result`, `truncate_tool_result`, and
    `ToolRegistry.execute`. `execute()` handles unknown tools, malformed
    argument shapes, schema violations, handler exceptions, and oversized
    outputs via one envelope (`success`, `tool`, `result`, `error`,
    `duration_ms`, `truncated`). `dispatch()` remains the legacy raw entry
    point for approved graph operations.
  - The runtime now executes through `REGISTRY.execute`, and the graph's
    `apply_changes` uses the same normalized interface.
  - Added shared `tools/path_utils.py` (`resolve_path`, `is_within_base`,
    `validate_target`) and removed the duplicated path helpers from
    `file_ops`, `project`, and `edit_ops` (assessment W1).
- Added registry tests for definitions/categories, category filtering,
  catalog output, duplicate registration, malformed argument shapes,
  normalized success/error envelopes, handler exceptions, truncation, and
  result helpers. Added `tests/test_path_utils.py`.
- Updated `README.md` with registry categories, the result envelope, and the
  category table.
- Tests: `uv run python -m unittest discover -s tests` → **107 passing**
  (90 prior + 17 new). `compileall` clean.
- **Next step: Phase 2 — Native LLM Tool Calling** (client-side
  schema/normalization review and provider-format verification).

### 2026-12-14 — Step 5 (Phase 2) completed

- Verified the tool-calling contract against the installed Groq SDK (1.7.0)
  and Groq documentation: `openai/gpt-oss-120b` supports local tool calling
  (no parallel tool use), using OpenAI-compatible function definitions
  (`tools=[{"type": "function", "function": {...}}]`), `tool_choice="auto"`,
  and JSON-string `function.arguments` in responses.
- Upgraded `LLMClient.chat_with_tools`:
  - Accepts conversation messages, tool definitions, and model configuration
    (`model` override plus `temperature`/`max_tokens`/`tool_choice`), while
    preserving `chat` (streaming/non-streaming) and `structured_chat`.
  - Sends tool definitions only when the list is non-empty, using the verified
    provider format.
  - Parses each tool call into the tool-call ID, name, parsed arguments dict,
    raw JSON text, and validation metadata (`parse_error`,
    `validation_errors`, `valid`, `error_type`).
  - Validates malformed/non-object JSON, missing/unknown/unoffered tool names,
    and schema violations in-band without raising.
  - Returns a normalized response: `content`, `tool_calls`, `finish_reason`,
    `has_tool_calls`.
  - Never executes tools or checks permissions.
- Extracted shared parsing helpers into `src/coding_agent/tool_calls.py`
  (`parse_tool_arguments`, `normalize_raw_arguments`) and generalized
  registry schema validation (`validate_schema_arguments`).
- Updated the runtime to consume the normalized client shape, honor client
  validation errors without executing invalid calls, pass the registry into
  the LLM client when supported, and keep re-validating at execution time.
- Added `tests/test_llm_tools.py` (11 tests) plus runtime integration tests
  for normalized calls, client validation errors, and stub clients without a
  `registry` keyword; 123 tests passing. `compileall` clean.
- Updated `README.md` and the Phase 2 note in
  `docs/architecture-assessment.md`.
- **Next step: close Phase 4 gaps** (structured denials, secret-file/
  protected-path rules, fuller approval display; see row 7).

### 2026-12-14 — Step 6 (Phase 4) completed

- Implemented the centralized permission and approval engine as a package
  replacing flat `permissions.py`, keeping legacy imports
  (`ALLOW`/`ASK`/`DENY`, `PermissionPolicy`, `is_dangerous_command`):
  - `permissions/rules.py` — configurable `PermissionRules` (secret-file
    patterns/policy, protected project/system dirs, dangerous/install/
    potentially-destructive command patterns, safe validation commands,
    per-tool overrides), secret/protected-path helpers, command classifiers,
    and JSON-backed `PermissionRuleStore`.
  - `permissions/engine.py` — `PermissionEngine`/`PermissionRequest`/
    `PermissionDecision` with hard security checks before modes/overrides/
    saved rules/session allowlists, readonly mode, safe validation allow,
    auto/ask behavior. LLM-supplied risk cannot override the registry.
  - `permissions/approval.py` — `ApprovalManager` prompt showing stage, tool,
    description, operation, target, risk, decision, arguments/command,
    reason, and diff/deletion preview; outcomes for once/session/rejected
    and typed deletion confirmations.
- Routed every runtime tool call through the engine with structured denial
  envelopes (`denied`, `permission`, `decision`, `reason`, `rule`,
  `error_type`, `approval_required`, `risk`, ...). Added config env vars
  `CODING_AGENT_SECRET_FILE_POLICY` / `CODING_AGENT_PERMISSION_RULES_PATH`.
- Hardened the graph: argument validation plus permission evaluation in
  `request_approval`, runtime-issued `approval_receipts` in `AgentState`,
  and `apply_changes` re-checks permissions and refuses missing receipts or
  denied operations. Runtime session approvals propagate to state.
- Added `tests/test_permission_engine.py` (17 tests) covering secret/protected
  paths, boundary/override resistance, configurable/saved rules, approval
  display, structured runtime/LLM denials, and graph receipt gating.
- Updated `README.md`, `.env.example`, and `docs/architecture-assessment.md`.
- Tests: `uv run python -m unittest discover -s tests` → **140 passing**.
  `compileall` clean; changed files formatted with Black.
- **Next step: Phase 5 — Project Context Engineering** (row 8; not started
  in this session).

### 2026-12-14 — Step 7 (Phase 5) completed

- Replaced flat `context.py` with a `context/` package, preserving the old
  public imports (`build_context`, `estimate_tokens`,
  `truncate_to_budget`, `load_project_instructions`, `extract_mentions`,
  `resolve_mentions`, `INSTRUCTION_FILES`):
  - `project.py` — project root/profile discovery: languages, frameworks,
    package managers, config files, structure, important directories, likely
    test/build commands, and read-only Git status. Added compact
    `format_project_profile` output for prompts.
  - `instructions.py` — finds/loads the most specific instruction file;
    callers label it untrusted project content.
  - `retrieval.py` — extracts symbols/paths from the request, searches source
    files, returns small snippets with definitions/imports, and follows a
    small number of local dependencies. Never dumps the whole project.
  - `compaction.py` — token estimation, context usage, tool-output bounds,
    older-interaction summarization, and budget-triggered message compaction.
    Preserves system prompt, original user request, recent turns, user
    constraints, inspected/changed files, pending operations, approvals,
    test results, denials, and execution status.
- Hardened `resolve_mentions`: mentions are resolved inside the approved
  project boundary and secret files are skipped (no permission bypass).
- Added typed context fields to `AgentState` (`project_profile`,
  languages/frameworks/managers/directories/commands, `git_status`,
  `retrieved_code`, `inspected_files`, `context_compactions`,
  `context_tokens`); updated CLI initial state and `prepare_next_task`.
- `inspect_project` now stores the discovery profile and retrieved sections;
  the proposal prompt and dynamic loop include project discovery, and the
  dynamic loop compacts messages near the context budget. `AgentSession` /
  `AgentLoopResult` track inspected files and compaction stats; tool results
  for reads are recorded as inspected files.
- Final reports/events now include estimated context tokens and compaction
  count.
- Added `tests/test_context_engineering.py` (13 tests) covering discovery,
  Git parsing, instruction trust labeling, bounded/secret-safe mentions,
  symbol retrieval + local imports, compaction preservation, tool-output
  bounds, runtime-loop compaction, and `inspect_project` integration.
- Updated `README.md` and `docs/architecture-assessment.md`.
- Tests: `uv run python -m unittest discover -s tests` → **153 passing**.
  `compileall` clean; changed files formatted with Black.
- **Next step: Phase 6 — Agent Modes** (row 9; not started in this session).

### 2026-12-15 — Step 8 (Phase 6) completed

- Added `src/coding_agent/modes.py` defining four agent modes with distinct
  capabilities and restrictions:
  - `build` — full starter tool surface; writes/deletes/commands still follow
    the permission policy and approval flow.
  - `plan` — read-only tools plus static syntax checks; no writes, destructive
    operations, or command execution; produces an implementation plan.
  - `explore` — strictly read-only structure/file/search/static checks.
  - `review` — read-only tools plus `run_tests` and `run_command` limited to
    safe validation commands (tests, linters, type checks, read-only Git
    commands such as `git diff`/`git status`); no automatic modifications.
- Added `agent_mode` to `PermissionEngine` / `PermissionPolicy`. Mode
  capabilities are checked after hard path/command security rules and before
  overrides, session approvals, and saved rules, with denial rule
  `agent_mode`. Hard security checks still take precedence.
- Added defense-in-depth enforcement in `runtime/tool_executor.py` (structured
  `mode_restricted` denial with rule `agent_mode`), tool filtering and mode
  prompt guidance in `runtime/agent_loop.py`, and `agent_mode` tracking in
  `AgentSession` / `AgentLoopResult`. `run_agent_loop` syncs the session and
  policy modes.
- Wired modes through the graph and CLI:
  - `CODING_AGENT_MODE` config (default `build`), normalized in CLI/state.
  - `AgentState.agent_mode` (default `build`), preserved by
    `prepare_next_task`; initial state set from config.
  - Non-build modes skip the modification approval prompt; `agent_loop`
    offers mode-specific tools; `propose_solution` uses mode-specific
    instructions; edges route non-build modes directly to `final_report`.
  - `request_approval`, `generate_edit_operations`, and `apply_changes` refuse
    writes in non-build modes even if called directly.
  - `final_report` prints the active mode and non-build mode output and logs
    the mode in events.
- Restored the intentionally buggy `dummy-project/` sample from history and
  made `tests/test_target_file_extraction.py` and
  `tests/test_validation_loop.py` resolve it relative to the repository root
  instead of a hard-coded `D:\Coding-Agent` path.
- Added `tests/test_agent_modes.py` (25 tests) covering mode definitions,
  model tool filtering, permission-engine denials/bypass resistance, runtime
  write/execution denial and defense in depth, Review safe-command allowance,
  Build behavior preservation, no-prompt routing, refusal nodes, and a full
  graph run in Plan mode that made no changes.
- Updated `README.md`, `docs/architecture-assessment.md`, and `.env.example`.
- Tests: `uv run python -m unittest discover -s tests` -> **178 passing**.
  `compileall` clean; changed files formatted with Black.
- **Next step: Phase 7 — Improve File Operations and Change Safety + Git tools**
  (row 10; not started in this session).

### 2026-12-15 — Step 9 (Phase 7) completed

- Hardened path handling: `tools/path_utils.py` adds `resolve_project_path`
  (strict approved-root resolution with traversal and symlink/junction escape
  checks, optional `follow_symlinks=False` for deleting links without touching
  targets) while keeping legacy `resolve_path`/`validate_target` for direct
  callers. `file_ops.py`, `project.py`, `edit_ops.py`, `formatting.py`,
  `terminal.py`, and the graph runtime now resolve against the project root;
  search/structure traversal skips escapes; `get_project_structure` never
  follows symlinks.
- Added encoding/line-ending safety (`tools/text_io.py`): detects UTF-8 with
  or without BOM, UTF-16/UTF-32 BOM, and cp1252/latin-1 fallback; edits operate
  on LF-normalized text in memory and write back with the original encoding,
  BOM, and newline style using atomic replacement. `edit_ops.py` creates
  numbered backups (never overwriting earlier `.coding-agent.bak` copies),
  returns a unified diff, validates syntax before writing, re-validates after
  writing/formatting, restores exact original bytes on post-write failure,
  and refuses modification when a backup cannot be created.
- Added session change tracking (`tools/change_tracker.py`): exact
  before/after bytes, action (`created`/`modified`/`deleted`), backups, and
  directory/symlink metadata recorded by edit/delete tools and runtime calls.
  `ChangeJournal.rollback()` undoes changes in reverse order and reports
  conflicts instead of overwriting files changed by the user afterward;
  successful/conflicted entries reconcile journal state. `AgentSession`
  exposes `rollback_changes()`; graph `apply_changes` runs in a journal
  context, rolls back only its own failed batch, records validation errors,
  and resets/retains session fields appropriately; `prepare_next_task` keeps
  the journal across sub-tasks; `final_report` reports validation errors,
  tracked changes, and the rollback strategy. `cli.create_initial_state()` and
  `AgentState` include the Phase 7 fields.
- Added safe Git integration (`tools/git_ops.py` + registry):
  - `git_status`, `git_diff`, `git_log` are read-only, project-scoped, reject
    `.git` internals and path escapes, and invoke Git with explicit argument
    lists (no shell).
  - `git_restore` is destructive/approval-gated, requires one explicit file,
    refuses whole-project restores, refuses to discard changes not provably
    made by the current agent session unless `allow_unrelated=True`, and
    records its action in the session journal. Agent-created untracked files
    are only removed when untouched since the agent wrote them; agent edits to
    pre-existing user changes are refused.
  - Runtime gates mutating tools in a dirty repository behind successful Git
    inspection (`git_inspection_required` denial until `git_status`/`git_diff`
    succeed; clean repositories are marked inspected automatically). Agent
    loop provides an `Existing Git state` summary and changed paths in the
    prompt; Build/system prompts require inspecting user changes and forbid
    automatic commit/push/discard of unrelated work.
  - Git commit/push/merge/rebase/tag commands are classified as potentially
    destructive; the starter tool set is now 13 tools (added `git_status`,
    `git_diff`, `git_log`; `git_restore` intentionally excluded from starter).
  - Added encoding-aware approval diffs for text edits and a `git_restore`
    approval preview; fixed side-effect tracking for `already_clean` restores.
- Restored the intentionally buggy `dummy-project/` sample as needed.
- Added `tests/test_file_safety.py` (17 tests: traversal/symlink/junction
  boundaries, symlink deletion, invalid/missing targets, numbered backups,
  diffs, UTF-8 BOM/CRLF, UTF-16 BOM, cp1252/latin-1, post-write syntax restore,
  journal reverse rollback, conflict preservation, runtime rollback, failed
  apply batch rollback, final report) and `tests/test_git_ops.py` (14 tests:
  status/diff/log, path/`.git` restrictions, no-shell invocation, restore
  refusals/no-op, session-verified restore and journal tracking, dirty-repo
  runtime gate, clean auto-inspection, approval preview, side-effect tracking).
- Updated `README.md`, `docs/architecture-assessment.md`, and this tracker.
- Tests: `uv run python -m unittest discover -s tests` -> **209 passing**
  (2 skipped: file symlink creation unavailable without privileges).
  `compileall` clean; changed files formatted with Black.
- **Next step: Phase 8 — Improve Verification and Recovery** (row 11; not
  started in this session).

### 2026-12-15 — Step 10 (Phase 8) completed

- Added `src/coding_agent/verification.py` implementing the verification
  lifecycle as a structured `VerificationReport`:
  - Inspect every modified file (existence, readability, encoding, line count);
    approved deletions are expected to be absent.
  - Generate a bounded unified diff from the exact before/after bytes in the
    session change journal.
  - Run syntax checks on every existing modified file.
  - Run the project's tests when test files exist (recording stdout/stderr/
    return code), or execute modified Python entry files directly when no suite
    exists.
  - Run linters/formatters only when the project explicitly configures them
    (`[tool.ruff]`, `[tool.black]`, `[tool.pylint]`, `.flake8`, `ruff.toml`,
    `.pylintrc`, `[flake8]` in setup.cfg/tox.ini). A missing tool is recorded as
    skipped, never passed.
  - Aggregate all errors into an `errors` inspection step.
- Rewrote `graph/nodes.validate_changes` to drive that lifecycle, copy the
  evidence onto `AgentState`, print concise results, and emit a
  `verification_result` event. Failures now increment `retry_count` (bounded by
  `max_retries`) so `route_after_validate` cannot loop indefinitely; the
  retry prompt now receives `validation_errors`, `verification_steps`, and the
  verification diff for correction.
- Added state fields: `verification_steps`, `verification_diff`,
  `tests_executed`, `tests_status`, `lint_status`, `lint_results`,
  `created_files`, `rejected_operations`, `skipped_operations`; updated
  `cli.create_initial_state()` and `prepare_next_task`.
- Tracked created files in `apply_changes` (restored on batch rollback) and in
  the `agent_loop` node; recorded rejected operations in `request_approval`
  and skipped operations for unsupported/invalid/denied/preview-failed/
  apply-failed operations.
- Expanded `final_report` to report: what changed (with backups), files
  created/modified/deleted, verification check counts and non-passing steps,
  tests executed and their status, test/lint excerpts, important
  implementation decisions, remaining issues (including rollback conflicts),
  rejected and skipped operations, and the rollback strategy. It never claims
  tests passed unless they were executed successfully.
- Added `tests/test_verification.py` (17 tests) covering fatal syntax errors,
  executed passing/failing tests, no-suite honesty, unavailable runners,
  configured/missing linters, journal diffs, missing files, bounded retries,
  routing, correction context, final-report sections, and rejected/created
  operation tracking.
- Updated `README.md` and `docs/architecture-assessment.md`.
- Tests: `uv run python -m unittest discover -s tests` -> **226 passing**
  (2 skipped: file symlink creation unavailable without privileges).
  `compileall` clean; changed files formatted with Black.
- **Next step: Phase 9 — Add Observability and Debugging** (not started in
  this session).

### 2026-12-15 — Step 11 (Phase 9) completed

- Reworked `events.py`:
  - Session IDs via a `ContextVar` (`set_session_id`, `reset_session_id`,
    `current_session_id`); every event carries `session_id` when one is active.
    The CLI sets its `thread_id` per task, and the runtime uses its
    `AgentSession.session_id` when no session is active.
  - Recursive redaction of secret-named fields (`api_key`, `token`,
    `password`, `authorization`, `env`, ...), known configured API keys, and
    API-key-like patterns (`gsk_`/`sk-`/`tvly-`/`Bearer`/`AKIA`/`key=value`
    forms). Values are capped at 4000 characters.
  - `emit_debug()` writes `debug.*` events only when `CODING_AGENT_DEBUG` is
    enabled (new `DEBUG_MODE` config).
- Added lifecycle events:
  - `user_request` and run-level `approval_result` in `user_input`.
  - `project_context_loaded` with bounded context metadata in `inspect_project`.
  - `llm_request`/`llm_response`/`llm_error` for graph LLM calls through a
    shared `_chat_with_events` helper (sizes only, never prompt/reply text).
  - `tool_selected` and `arguments_validated` in the runtime tool executor;
    `agent_mode` added to permission events.
  - `retry` / `retry_exhausted` when verification consumes or exhausts the
    retry budget.
  - `final_completion` in the CLI after each completed graph run.
- Debug-mode events (observable decision inputs, not model reasoning):
  `debug.tool_surface`, `debug.model_output`, `debug.tool_selection`
  (argument previews summarize content as `<N chars>`), and
  `debug.tool_decision_inputs` / `debug.permission_outcome`.
- Added `AgentSession.session_id` and `AgentLoopResult.session_id`.
- Added `tests/test_observability.py` (8 tests) covering session IDs, secret
  redaction, truncation, debug gating, request/approval events, project
  context events, CLI completion events, the tool lifecycle, and a full debug
  agent-loop run verifying no file content reaches the log.
- Updated `README.md`, `.env.example`, and `docs/architecture-assessment.md`.
- Tests: `uv run python -m unittest discover -s tests` -> **234 passing**
  (2 skipped: file symlink creation unavailable without privileges).
  `compileall` clean; changed files formatted with Black.
- **Next step: Phase 10 - Preserve and Improve LangGraph Integration** (not
  started in this session).

### 2026-12-15 — Step 12 (Phase 10) completed

- Evaluated the existing architecture against the Phase 10 options and kept
  LangGraph as the high-level workflow orchestrator. No technical reason was
  found to remove it: the graph already owns workflow state and routing, and
  the dynamic tool loop already runs in a dedicated runtime component.
- Documented the ownership boundary in `README.md` and
  `docs/architecture-assessment.md`:
  - `graph/` (builder, edges, nodes): workflow state transitions and routing.
  - `runtime/agent_loop.py`: the LLM <-> tool conversation loop.
  - `runtime/tool_executor.py`: tool-call validation, permission/approval
    gating, and execution.
  - `tools/` via `ToolRegistry.execute`: tool implementations and result
    envelopes.
  - `graph/nodes.apply_changes`: application of an already-approved,
    deterministic operation batch (not a second LLM loop).
- Removed duplicated/dead state-transition code:
  - `edges.route_after_analyze` returned `inspect_project` on both branches;
    the builder now uses a direct `analyze_request -> inspect_project` edge.
  - Deleted the unused `retry_or_finish` node. `validate_changes` records
    failures and consumes the retry budget; `route_after_validate` owns the
    retry/finish decision, so there is one owner for that transition.
- Added `tests/test_architecture.py` (8 tests) enforcing the boundary:
  runtime files import neither the graph package nor LangGraph; LangGraph is
  imported only by `graph/builder.py`; the compiled `StateGraph(AgentState)`
  orchestrator remains; the `agent_loop` node contains exactly one
  `run_agent_loop` call and no `while` loop; `run_agent_loop`,
  `chat_with_tools`, and `execute_tool_calls` have single production call
  sites; and the runtime is wired as exactly one graph node.
- Tests: `uv run python -m unittest discover -s tests` -> **242 passing**
  (2 skipped: file symlink creation unavailable without privileges).
  `compileall` clean; changed files formatted with Black.
- **Next step: Phase 11 - Testing Requirements** (not started in this
  session).

### 2026-12-15 — Step 13 (Phase 11) completed

- Audited the existing 242-test suite against every Phase 11 minimum and
  confirmed coverage for the tool registry (registration, duplicate
  rejection, definition validation, unknown tools, invalid arguments,
  execution errors, truncation), the permission engine (allowed,
  approval-required, denied, invalid/outside paths, external directories,
  approval rejection, secret/protected denials, hard-denial bypass
  resistance), file operations (modification, backups, syntax validation,
  diffs, rollback, traversal, symlink/junction boundaries), and the agent
  runtime (normal completion, one tool call, multiple calls in one turn,
  parallel reads, max steps, repeated calls, cancellation, provider errors).
- Added tests for the remaining gaps:
  - `test_registry.py`: `REGISTRY.get` returns a registered spec and `None`
    for unknown tools (`test_get_returns_a_registered_spec_and_none_for_unknown_tools`).
  - `test_llm_tools.py`: multiple tool calls are normalized in order with
    independent validation (`test_multiple_tool_calls_are_all_normalized_in_order`)
    and provider errors propagate after a single failed client call
    (`test_provider_error_is_raised_after_the_client`).
  - `test_runtime.py`: sequential tool calls across turns
    (`test_loop_executes_sequential_tool_calls_across_turns`) and the loop
    continuing after a tool execution failure
    (`test_loop_continues_after_tool_execution_failure`).
- All tests use mocked LLM responses and temporary project directories; none
  make paid API calls.
- Tests: `uv run python -m unittest discover -s tests` -> **247 passing**
  (2 skipped: file symlink creation unavailable without privileges).
  `compileall` clean; changed test files formatted with Black.
- **Next step: Phase 13 - Terminal UI/UX Modernization** (completed below).

### 2026-12-15 — Step 14 (Phase 12) completed

- Added `docs/architecture.md`, a complete architecture reference with a
  table of contents and Mermaid diagrams covering:
  1. Overall architecture and the ownership boundary.
  2. The LangGraph agent execution lifecycle (node inventory + routing).
  3. The tool registry (`ToolSpec` fields, categories, starter set, result
     envelope).
  4. Native LLM tool calling (request shape, normalized response, three-level
     validation).
  5. The permission system (decision ordering diagram, configurable rules).
  6. The approval workflow (run-level, stage-level, typed deletion
     confirmations, receipts).
  7. Project context management (discovery, instructions, retrieval,
     mentions, compaction).
  8. Agent modes (Build/Plan/Explore/Review and their enforcement points).
  9. The verification and recovery process (lifecycle, honesty rules,
     bounded retries, rollback).
  10. How to add a new tool (handler + `ToolSpec` + exposure + tests, with
      code).
  11. How to add a new permission rule (per-tool overrides, saved JSON,
      command/path classes, precedence, tests).
  12. How to run tests (full suite, one module, compileall, Black).
  Plus a configuration reference table.
- Updated `README.md`: linked the new architecture document, added the
  `docs/` directory to the project tree, added per-module test instructions
  and a note that tests use mocks and make no paid API calls, and added an
  "Extending the Agent" section with quick add-a-tool and add-a-permission-rule
  recipes.
- Updated `docs/architecture-assessment.md` with a Phase 12 note and marked
  Phase 12 done in the recommended order.
- Documentation-only change; `uv run python -m unittest discover -s tests`
  still reports **247 passing** (2 skipped: file symlink creation unavailable
  without privileges). `compileall` clean.

### 2026-12-15 — Step 16 (Phase 13) completed

- Added `src/coding_agent/ui/` with semantic Rich styles and five selectable
  themes. Monochrome is the default; the active theme is persisted to the
  platform config directory, invalid preferences fall back safely, and
  `NO_COLOR`/non-TTY output disables ANSI styling.
- Replaced the basic startup line with a compact HashCode header. Graph node
  feedback now uses the shared Rich console; verification summaries use a
  reusable report component, and approval requests render their target,
  arguments, risk, reason, proposed diff, or deletion preview in one panel.
- Added prompt_toolkit multiline input with history and graceful cancellation,
  EOF handling, and a plain-input fallback. Added local slash commands for
  help, themes, modes, status, clear, and exit; these are handled before the
  request reaches the graph's model workflow.
- Added `rich` and `prompt_toolkit` dependencies and updated `uv.lock`. Added
  isolated UI tests for theme persistence/fallback, color handling, command
  parsing, input cancellation/EOF, approval, errors, and verification output.
- Updated README terminal usage instructions. `uv run python -m unittest
  discover -s tests` reports **256 tests run: 254 passed, 2 skipped** (symlink
  tests are skipped because this environment does not permit symlink creation).
  `uv run python -m compileall
  -q src main.py tests` completed cleanly.
- **Phase 13 is complete.**

### 2026-12-15 - Environment and checkpoint serialization fix

- `python .\main.py` failed with `ModuleNotFoundError: No module named 'rich'`.
  Root cause: the system Python was used instead of the project environment;
  `rich`/`prompt_toolkit` are declared dependencies and are installed in
  `.venv`. `uv sync` confirmed the environment is current. Updated the README
  "Run with Python" instructions to use `uv run python main.py` (or an
  activated `.venv`) instead of a bare `python main.py`.
- An end-to-end CLI run surfaced a LangGraph checkpoint warning:
  `ChangeJournal` was deserialized without being registered. Registered
  `ChangeJournal` and `FileChange` with the graph's `JsonPlusSerializer`
  allowlist in `graph/builder.py` and added a checkpoint serde round-trip test
  in `tests/test_file_safety.py`.
- End-to-end error-path run (no API key, no paid call) worked as designed:
  the agent loop failed safely, routed to the final report, and the CLI
  returned to the next prompt and exited cleanly on EOF.
- Tests: `uv run python -m unittest discover -s tests` -> **257 passing**
  (2 skipped: file symlink creation unavailable). `compileall` clean.

### 2026-12-15 - Startup exit hint

- The startup header now shows how to leave the session:
  `Exit: /exit | exit | quit | q | Ctrl+D` plus the local command list
  (`/help /theme /mode /status /clear`) in `ui/components.py`.
- Updated the README exit instructions (`/exit` and Ctrl+D, Ctrl+C cancels
  input only) and added a UI render test.
- Tests: `uv run python -m unittest discover -s tests` -> **258 passing**
  (2 skipped: file symlink creation unavailable).

### 2026-12-15 - Submit-on-Enter input fix

- Investigated the reported blank response after typing at the terminal prompt.
  The TTY prompt used `prompt_toolkit` with `multiline=True`, so Enter inserted
  a newline and never returned the request to the graph. The actual pending
  tracker in this checkout is `UPGRADE_PROGRESS.md`; `PENDING_UPGRADES.md` is
  absent.
- Changed the interactive prompt to submit on Enter and added Ctrl+Enter
  (terminal Ctrl+J/LF) as an explicit newline insertion key. Updated README
  input guidance and added UI regression tests for both behaviors.
- Validation: `python -m unittest tests.test_ui` -> **12 passing**;
  `python -m unittest discover -s tests` -> **260 passing, 2 skipped**;
  `python -m compileall -q src main.py tests` completed cleanly. All agent
  behavior tests use mocked LLM replies; no paid provider calls were made.

### 2026-12-15 - Terminal UI refinement

- Replaced the framed startup block with the scaled ASCII/ANSI-derived
  `assets/hashcode.ans` wordmark and compact project/mode/theme identity.
- Added a composer toolbar showing mode, permission setting, model, and
  Enter/Ctrl+Enter shortcuts. Interactive prompts now display their supplied
  labels, including approval questions.
- Unified node progress markers and replaced the long terminal final report
  with a compact result summary. Detailed verification, decisions, rejected and
  skipped operations remain in the structured completion event.
- LLM tool-loop errors now stop the workflow at the first provider failure;
  they display once in the task summary instead of triggering a second LLM
  request through the legacy proposal fallback.
- Tests: `python -m unittest discover -s tests` -> **260 passing, 2 skipped**;
  `python -m compileall -q src main.py tests` completed cleanly.

### 2026-12-16 - SVG terminal wordmark

- Replaced the low-resolution ANSI-to-ASCII approximation with a standard
  library rasterizer for `assets/hashcode.svg`. It renders the original gray
  and white polygon paths as truecolor upper/lower terminal pixels while
  preserving the SVG aspect ratio. No rasterization dependency was added.
- Focused UI logo/header tests: **2 passed**; `compileall` clean.

### 2026-12-16 - Intent-aware routing and direct conversation replies

- Added a local, zero-token request intent classifier (`intent.py`):
  greetings, small talk, thanks/acknowledgements, identity/capability
  questions, and general questions with no project reference route to
  `conversation`; any path, `@mention`, file name, error, coding verb, or
  project term routes to `project`. Project cues always win, so
  `hi, fix app.py` or `hi, check my project` never skips project analysis.
- Added `direct_response` graph node: conversational messages get one
  lightweight LLM reply with no project discovery, code retrieval, Git
  inspection, run-level approval prompt, tool loop, verification, or file
  changes. `user_input` skips the run approval prompt for conversation and
  records `request_intent` / `approval_result` events.
- Added `AgentState.request_intent` and `AgentState.direct_response` (plus
  `create_initial_state` entries and `prepare_next_task` reset).
- Build-mode dynamic loop: when the tool loop completes with a final answer
  and no file changes, `route_after_agent_loop` now routes to `final_report`
  and renders `agent_findings` directly instead of spending extra proposal
  and operation-generation LLM calls.
- Updated README (overview, highlights, architecture diagram, state list,
  Conversation vs project requests guide, examples, permissions, runtime
  fallback description, events) and `docs/architecture.md` (layout, node
  table, lifecycle diagram).
- Added `tests/test_conversation_routing.py` covering classification,
  routing, approval skip, direct-response success/failure, conversation
  final report, build-mode findings report, and a full-graph greeting run
  that asserts project discovery, code retrieval, and the tool loop never run.
- Tests: `uv run python -m unittest discover -s tests` -> **275 tests,
  273 passing, 2 skipped** (symlink creation unavailable). `compileall` clean.

### 2026-12-16 - Phase 14 (Windows CLI Distribution & Installation System) completed

- Packaging (`pyproject.toml`, `uv.lock`): distribution `hashcode-cli`
  0.1.0, Python `>=3.14`, MIT license/readme, runtime dependencies,
  `hashcode = "coding_agent.cli:main"` plus legacy `coding-agent` script,
  packaged `assets/hashcode.svg`; `version.py` reports installed package
  metadata with `"0.1.0"` fallback. Added `paths.py` for per-user config
  (`%APPDATA%/hashcode`, `HASHCODE_CONFIG_DIR` override supported for tests)
  and installed-package log root (current working directory); source checkouts
  retain repository-root logs and `.env` fallback.
- Installer (`installer/install.ps1`): Windows PowerShell 5.1/7+ compatible
  library and top-level runner; validates Windows and x64/ARM64; detects
  Python 3.14+; uses existing `uv` or downloads official uv zip from GitHub
  releases and verifies its published `.sha256` before extraction/execution;
  runs isolated `uv tool install --force --no-config --default-index
  https://pypi.org/simple`; merges `uv tool dir --bin` into user PATH only when
  missing while preserving unrelated entries/registry value kind; verifies
  `hashcode --version`/`--help` output and prints next steps. Scrubs
  third-party `UV_*` index/find-links/config env vars for uv calls. File mode
  exits 0/1; `irm | iex` throws on failure without calling `exit`. Installer
  tests use local fake uv/checksum/zip and in-memory registry overrides; no
  network or real PATH changes.
- CLI/distribution (`cli.py`, `distribution.py`, `setup_config.py`,
  `config.py`, `llm.py`, `tools/web.py`): added `--version`/`--help`,
  `setup` (hidden input; validates prefixes/length/placeholders; atomic private
  config writes; preserves comments/order/unrelated keys; cancel leaves config
  unchanged; never prints secrets), `update [VERSION]`/`--version VERSION`
  (validates version, official PyPI index, scrubs index env, preserves config,
  defers replacement after process exit when running inside a uv tool env),
  and `uninstall` (confirmation, preserves config by default;
  `--purge-config` removes only HashCode-owned config/history/temp files;
  deferred helper survives active uv tool process). Existing project `.env`
  and explicit environment precedence preserved; user config is fallback only.
- Release/CI/docs: added `scripts/validate_dist.py`, `.github/workflows/ci.yml`
  (Windows tests, compile, build/validate), and `.github/workflows/release.yml`
  (only `release: types: [published]`; tag/version validation, tests,
  wheel/sdist validation, `SHA256SUMS.txt`, PyPI trusted publishing via
  protected `pypi` environment, GitHub release asset upload). Updated README
  with Windows install/requirements/setup/commands/update/uninstall/
  architecture/troubleshooting/security/testing/release instructions and
  documented `https://YOUR-DOMAIN.com/install.ps1` as a placeholder with
  HTTPS/static hosting/provenance requirements (no live domain invented).
- Tests added: `tests/test_distribution.py` (35 tests), `tests/test_packaging.py`
  (6 tests: distribution validation plus isolated uv tool install, startup,
  config precedence, repeated install, deferred uninstall), and
  `tests/test_installer.py` (13 tests: parser, architecture, Python
  compatibility/discovery, PATH merge/registry overrides, SHA-256, mocked uv
  download/checksum, env scrubbing, uv command flags, full mocked install flow,
  top-level file/IEX exit behavior, missing Python).
- Validation: `uv run python -m unittest discover -s tests` -> **329 tests,
  2 skipped** (symlink privilege unavailable; 327 passing); `compileall` clean;
  Black formatting applied to changed Python files; `uv build` + `scripts/
  validate_dist.py` validated wheel/sdist contents, entry points, metadata,
  dependencies, license, README, and logo. All Phase 14 changes remain
  uncommitted.

### 2026-12-16 - opencode-inspired terminal UI/UX

- Replaced the oversized centered pixel logo with a compact three-row block
  wordmark (`hash` muted, `code` bright) and a single identity line
  (`build · Project`). `assets/hashcode.svg` and the truecolor rasterizer remain
  available as the full-size brand asset.
- Added the `opencode` theme and made it the default: warm dark palette with
  `#eeeeee` text, `#808080` muted, `#f5a742` orange, `#7699fe` blue, `#484848`
  borders, and muted diff colors. `monochrome`, `tokyo-night`,
  `catppuccin-mocha`, `dracula`, and `nord` remain selectable.
- Reworked the composer after opencode's prompt box: `┃` left rail with the
  active agent and model, `Ask anything…  (/help for commands)` placeholder,
  slash-command completion, `┃` continuation for wrapped or multiline input, and
  lowercase hints (`ctrl+enter newline  enter send  /help`).
- Replaced boxed Rich panels with inline opencode-style blocks: `▣` completion
  markers for task reports and summaries, an inline `┃` permission dialog with
  `△ Permission required`, `┃ Error` blocks, `✗`/`✓`/`◐` stage markers,
  `▣ Solution`, `▣ File operations`, and `▣ Next task`. All summary fields and
  actionable error text are preserved.
- Added an encoding-aware glyph fallback (`symbol()`), so legacy Windows
  consoles and cp1252 pipes render ASCII markers (`|`, `*`, `x`, `+`, `>`,
  `!`) instead of raising `UnicodeEncodeError`.
- Updated `tests/test_ui.py` for the new default theme, header, composer
  fragments, toolbar hints, slash completion, and block wordmark. Updated the
  README usage section.
- Validation: `uv run python -m unittest discover -s tests` -> **331 tests,
  329 passing, 2 skipped** (symlink privilege unavailable). Black clean on the
  changed files. All changes remain uncommitted.

### 2026-12-16 - Brand wordmark in the CLI and README

- The CLI header now renders the `#hashcode` block wordmark from
  `assets/hashcode_logo.py` (compact 3-row variant: gray `hash`, white `code`,
  shaded counters) through `ui/logo.py`. The glyph data is ported into the
  package so installed builds do not depend on the repository `assets/` folder;
  non-UTF-8 or non-color output keeps the plain `hashcode` fallback.
- The README header image now points at `assets/hashcode-logo-transparent.svg`.
- Tests: `uv run python -m unittest discover -s tests` -> **331 tests, 329
  passing, 2 skipped**.

### 2026-12-16 - Streaming feedback, thinking drawer, and highlighted approvals

- Added `ui/activity.py`: a threaded, in-place spinner for slow LLM and tool
  calls (terminal only), plus `ThinkingDrawer`, which collects streamed model
  reasoning, derives a per-call title from the reasoning itself, and prints a
  single collapsed line (`▸ Thinking · <title> · <n>s · /thinking to expand`).
  `/thinking [on|off]` expands or collapses the last drawer.
- `llm.py` now supports reasoning/content callbacks while streaming
  (`chat(..., on_reasoning=, on_content=)` and `stream_chat(...)`), reads
  `delta.reasoning` / `delta.reasoning_content`, and writes reasoning to
  `response.md` under a separate `### Model reasoning` section
  (`response_log.append_reasoning`).
- `_chat_with_events` streams through the drawer when the client supports it
  (scripted test LLMs keep the plain path); the agent tool loop runs behind the
  spinner. The main request and permission prompts now show a `┃` input row,
  with orange rails for approvals and red rails for deletions, and concise
  `yes / always / no` wording.
- Added `ui/markdown.py`: style-only Markdown rendering (headings, bullets,
  numbered lists, blockquotes, inline code, bold/italic, fenced code) used for
  assistant replies and solution proposals. The visible text is unchanged.
- `prompts.py`: `/thinking` in the command list and completion, orange mode
  badge, permission/danger prompt styles.
- README documents the thinking drawer, streaming feedback, colored output,
  highlighted approvals, and notes that the terminal font is terminal-owned.
- Tests added for the thinking drawer/toggle, Markdown styling, approval
  prompt frame, and streamed reasoning/content forwarding.
  `uv run python -m unittest discover -s tests` -> **335 tests, 333 passing,
  2 skipped**; Black clean. All changes remain uncommitted.

### 2026-12-17 - Transcript, composer, and observable activity refinement

- Added a shaded user-message panel and a continuous dark background for the
  prompt input, metadata, and permission prompt rows.
- Added a Ctrl+P searchable command picker using the existing slash-command
  completions. Escape restores the prompt draft; approval input is unaffected.
- Added a collapsed summary of actual runtime tool calls grouped by reads,
  commands, and other categories. `/activity` expands the latest group;
  `/tools` and `/thinking` are aliases.
- Streamed user-facing replies and proposals into a temporary live view with
  an activity indicator; the completed response is then rendered once in the
  normal Markdown style.
- Removed provider reasoning from terminal rendering and `response.md`;
  `/thinking` now opens only observable tool activity. The LLM stream continues
  to deliver user-facing content callbacks and the live status indicator.
- Updated README usage notes and the existing tests that covered the old
  reasoning drawer behavior.

### 2026-12-17 - Welcome layout and transcript spacing

- Vertically centered the startup welcome view. The first submitted request
  clears that view and begins a clean transcript; subsequent input stays near
  the latest output at the terminal bottom.
- Erased the submitted prompt_toolkit composer echo so each request is shown
  once in its shaded `You` panel.
- Added blank-line separation after submitted requests and assistant replies so
  the progress status, answer, and next composer are easier to distinguish.
- Updated README usage notes for the welcome and conversation layouts.

### 2026-12-17 - Composer dimensions and metadata alignment

- Expanded the input surface to four terminal rows, with a continuous dark
  background and blue left rail. The mode, model, provider, and permission
  metadata now sit on the panel's bottom row.
- Moved the shortcut footer below the composer and aligned it to the right.
- Added Shift+Tab mode cycling so the displayed agent shortcut is functional.
- Updated the UI tests and README description for the composer layout.
