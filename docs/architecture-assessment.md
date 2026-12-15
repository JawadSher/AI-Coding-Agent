# Architecture Assessment — AI Coding Agent (upgrades.md §2)

> Produced by following §2 of [`upgrades.md`](../upgrades.md): inspect the
> complete project, verify everything against actual source (not the brief's
> assumptions), and record duplicated logic / architectural weaknesses before
> implementation. Baseline verified 2026-12-14: **61 tests passing**, clean
> git tree except `UPGRADE_PROGRESS.md`.
>
> Companion file: [`UPGRADE_PROGRESS.md`](../UPGRADE_PROGRESS.md) tracks which
> upgrade steps are done/pending. This document is the §2 deliverable.

## 1. Project structure (verified)

```text
main.py                     CLI shim: adds src/ to sys.path, calls cli.main()
pyproject.toml              uv project; deps: groq, langgraph, python-dotenv,
                            tavily-python, black; script: coding-agent
src/coding_agent/
  cli.py                    task loop, initial state, thread_id, log reset
  config.py                 env loading + all tunables (model, modes, budgets)
  context/
    __init__.py             instructions + @mentions + budgeted assembly
    project.py              language/framework/PM/command/Git discovery
    instructions.py         project instruction files (untrusted content)
    retrieval.py            symbol-based code retrieval + local imports
    compaction.py           token awareness, tool-output bounds, history compaction
  events.py                 JSONL event log (events.jsonl)
  llm.py                    Groq wrapper: chat / structured_chat / chat_with_tools
  modes.py                  Agent modes (build/plan/explore/review): tool surfaces, capability restrictions, prompts
  permissions/
    __init__.py             backward-compatible public exports + PermissionPolicy
    rules.py                configurable rules, path/command classifiers, saved-rule store
    engine.py               PermissionEngine (decisions, hard checks, overrides)
    approval.py             approval prompt (tool/arguments/target/diff/reason) + outcomes
  response_log.py           response.md prompt/response logging
  state.py                  AgentState (Pydantic)
  graph/
    builder.py              StateGraph assembly + MemorySaver checkpointer
    edges.py                conditional routing functions
    nodes.py                ALL node logic (~1100 lines, largest file)
  tools/
    edit_ops.py             writes/deletes with safeguards (452 lines)
    file_ops.py             read/search tools
    formatting.py           language detect, syntax validate, format
    project.py              exploration tools
    registry.py             ToolSpec registry: schemas, risk, dispatch (456 lines)
    terminal.py             run_command (timeout), run_tests, syntax checks
    web.py                  Tavily search
tests/                      9 test modules, 61 tests (unittest)
dummy-project/              intentionally buggy sample project for manual runs
```

## 2. Documentation (verified)

- `README.md` — accurate: describes the current flow including the agent
  tool-loop, permission modes, registry, context, and events. Architecture
  diagram matches `builder.py`.
- `prompt.md` — project requirements doc; tool list matches the registry.
- `upgrades.md` — the upgrade brief itself (this assessment's input).
- `UPGRADE_PROGRESS.md` — step tracker for future agents (created with §2).

## 3. LangGraph graph and nodes (verified)

Nodes in `graph/builder.py` (12): `user_input` → `analyze_request` →
`inspect_project` → (`investigate_error` for error category) →
`research_problem` → `agent_loop` → `propose_solution` →
`request_approval` → `apply_changes` → `validate_changes` →
(`prepare_next_task` loop for multi-part requests) → `final_report` → END.

Edges (`graph/edges.py`): routing is state-driven via `execution_status`
prefixes (`proposal_failed`, `apply_error`, `agent_loop_failed`), `approval_status`,
`validation_status`, and `retry_count >= max_retries`.

Node inventory in `graph/nodes.py` (24 functions):

| Node | Role |
|---|---|
| `user_input` | Reads request, splits multi-part tasks, run-level approval prompt, resets logs |
| `analyze_request` | Classifies input (directory/file/error/request) without an LLM call |
| `inspect_project` | Resolves project root + target file, loads structure/configs/target content, instructions, `@mentions` |
| `investigate_error` | LLM root-cause analysis of tracebacks |
| `research_problem` | Tavily search on root cause |
| `agent_loop` | Bounded (8-step) native tool-calling exploration with read-only tools; graceful fallback |
| `propose_solution` | LLM prose proposal using budgeted context |
| `request_approval` | Generates JSON ops, classifies each via permission policy, diff/deletion previews, per-stage approval |
| `generate_edit_operations` | LLM → JSON ops; idempotency filtering (create/insert/replace/delete already-applied) |
| `apply_changes` | Dispatches approved ops through the registry |
| `validate_changes` | Syntax checks → tests → direct execution; deleted-path aware |
| `prepare_next_task` | Advances multi-part requests |
| `final_report` | Terminal summary + event emission |

Helpers: `append_task_summary` (rolling 8-entry summary), `_policy`,
`_operation_diff`, `summarize_llm_error`, `split_task_request`,
`extract_target_file`, `extract_mentioned_file`, `default_approval_stage`,
`_approve_deletion` (compat shim delegating to the policy).

## 4. AgentState and state flow (verified)

`state.py` — Pydantic model, ~30 fields in groups: request/project context,
error analysis, dependency info (untyped `dict` — also used to stash
`input_category`, `structure`, `config_files`, `target_file`), research,
rolling `task_summary`, `pending_tasks`, proposal/approval/operations,
modified/deleted tracking, test/validation, retry counters, execution status,
agent-loop findings/steps, permission mode + agent mode + session allowlist, project
instructions, mentioned files.

State flow notes:

- Nodes mutate and return the same `AgentState`; LangGraph merges by field.
- `cli.create_initial_state()` builds a fresh dict per task; the CLI loop
  passes a stable `thread_id` so the `MemorySaver` checkpointer can resume.
- `prepare_next_task` manually resets per-sub-task fields (easy to forget a
  field — see weakness W6).

## 5. LLM client and Groq handling (verified)

`llm.py` — `LLMClient` wraps `groq.Groq`:

- `chat()` — plain completions, optional streaming to `response.md`.
- `structured_chat()` — `response_format` passthrough.
- `chat_with_tools()` — native function calling (`tools=`, `tool_choice="auto"`),
  returns normalized `{content, tool_calls:[{id,name,arguments}]}`.
- `_create_with_retry()` — retries transient failures (429/5xx/network) up to
  `LLM_MAX_RETRIES=3` with exponential backoff; non-transient errors raise.
- Model from `GROQ_MODEL` env (default `openai/gpt-oss-120b`); key required.

Gaps vs Phase 2 spec (addressed in Phase 2): tool-call arguments are now
parsed and validated against the offered/registered tool schemas inside
`LLMClient.chat_with_tools` (via shared `tool_calls.py` helpers); malformed
JSON, unknown/unoffered tools, and schema violations are returned as explicit
validation metadata to the runtime instead of silently becoming `{}`.

## 6. Tool modules: input/output behavior (verified)

All tools return plain dicts (no common envelope — see W3). 25 registered
tools in `tools/registry.py` (`ToolSpec`: name, description, JSON-Schema
parameters, risk, handler, approval_stage, operation, read_only):

| Module | Tools | Behavior |
|---|---|---|
| `project.py` | `list_directory`, `find_files`, `get_project_structure`, `get_file_metadata` | Read-only exploration; errors returned as `{"error": ...}` |
| `file_ops.py` | `read_file`, `read_file_lines`, `search_in_file`, `search_project`, `find_function_or_class` | UTF-8 reads; `search_project` skips dot-paths/binary |
| `edit_ops.py` | `replace_text`, `replace_lines`, `insert_lines`, `create_file`, `preview_delete`, `delete_file`, `delete_directory`, `delete_path`, `get_file_diff` | Writes/deletes with safeguards (§8) |
| `terminal.py` | `run_command` (120s timeout), `run_tests` (pytest→unittest), `check_python_syntax`, `check_source_syntax` | `shell=True` execution |
| `formatting.py` | `detect_language`, `validate_syntax`, `format_document` | Python compile / gcc `-fsyntax-only` / Black / clang-format |
| `web.py` | `tavily_search` | Returns `{title,url,content}` list |

Registry dispatch (`ToolRegistry.dispatch`) injects `base` when the schema
declares it, catches `TypeError`/exceptions, and returns
`{"success": False, "error": ...}` for unknown tools. The LLM-facing
`openai_tools(read_only_only=True)` currently exposes **all 16 read-only
tools** (Phase 1 spec wants a curated starter set of 10, categorized).

## 7. Approval mechanism (verified)

Two layers:

1. **Run-level** (`user_input`): one yes/no for the whole run
   (`approval_status` pending→approved/rejected).
2. **Per-stage** (`request_approval` + `permissions.PermissionPolicy`):
   each generated operation is classified allow/ask/deny by risk + mode
   (`ask`/`auto`/`readonly`), session allowlist, and the dangerous-command
   denylist. ASK stages show a diff preview (edits) or deletion preview
   (deletes) and prompt via `confirm_stage`; deletions use typed
   confirmation (`DELETE`, `DELETE <project-name>`). Decisions are emitted
   to `events.jsonl`.

Gaps vs Phase 4 spec: denials are printed/skipped but **not** returned to the
LLM as structured results (the loop is read-only, so this matters once writes
enter the loop); no `.env`/secret-file read denial; no protected-path rules;
approval prompt does not show full tool arguments for non-file tools.

> **Phase 4 update:** all gaps above are implemented. The `permissions/`
> package centralizes decisions (`allow`/`ask`/`deny`) in `PermissionEngine`
> with configurable `PermissionRules` (secret-file policy, protected paths,
> command risk classes, safe validation commands, per-tool overrides, saved
> JSON rules) and one `ApprovalManager` prompt showing tool, description,
> operation, target, arguments/command, risk, reason, and diff/deletion
> preview. Runtime denials are structured envelopes returned to the LLM;
> graph `apply_changes` re-evaluates permissions and requires runtime-issued
> approval receipts for `ask` operations. See `UPGRADE_PROGRESS.md` row 7 and
> `tests/test_permission_engine.py`.

## 8. File-operation safeguards (verified)

In `tools/edit_ops.py`:

- **Path boundary:** `_validate_target` resolves the target and requires it
  inside the approved project base (`relative_to` check) — traversal and
  symlink escapes are rejected because resolution follows symlinks.
- **Backups:** `_backup_file` (writes) and `_backup_path` (deletes) copy to
  `<name>.coding-agent.bak` before modification; delete backups preserve
  symlinks (`copytree(symlinks=True)`), and `_remove_path` never follows
  symlinks when deleting.
- **Pre-write validation:** `_write_validated` runs `validate_syntax`
  (Python compile; C/C++ via compiler when present) and refuses invalid
  content; `create_file` validates before writing and creates parent dirs.
- **Exact-match edits:** `replace_text` requires a unique match by default.
- **Diffs:** `_make_diff` (unified diff) returned by writes and shown at
  approval via `_operation_diff`.
- **Project-root protection:** `delete_path` refuses the root unless
  `allow_project_root=True` (only set after typed `DELETE <name>` approval);
  `delete_directory` always refuses the root.

Gaps vs Phase 7 spec: writes always use UTF-8 and `\n` (no encoding/line-ending
preservation); rollback = manual rename of `.bak` (no session-scoped undo);
no Git tools (`git_status`/`git_diff`/`git_log`/`git_restore`).

> **Phase 7 update:** all Phase 7 gaps are closed — strict root/symlink path
> resolution, encoding/newline/BOM preservation, pre- and post-write syntax
> validation with restore on failure, numbered backups, pre-write diffs,
> session-scoped conflict-aware rollback, and safe Git status/diff/log/restore
> tools. See the Phase 7 update note below and `UPGRADE_PROGRESS.md` row 10.

## 9. Error handling, retry, and tests (verified)

- **LLM errors:** transient retry with backoff (`llm.py`); nodes catch and
  summarize (`summarize_llm_error` strips provider metadata); proposal/op
  generation failures stop the task safely (`proposal_failed`,
  `operation_generation_failed` → final report, no writes).
- **Tool errors:** tools return error dicts instead of raising; registry
  dispatch catches exceptions; `apply_changes` marks `apply_error` and skips
  validation.
- **Retry loop:** `validate_changes` failure → `propose_solution` again until
  `retry_count >= max_retries` (5) → final report. Idempotency filters in
  `generate_edit_operations` prevent re-asking for already-applied ops.
- **Tests:** 61 unittest tests across 9 modules (registry, permissions,
  context, agent loop, deletion, validation loop, LLM output, target
  extraction, CLI loop) — all passing. Run:
  `uv run python -m unittest discover -s tests`.

## 10. Duplicated logic and architectural weaknesses

| # | Weakness | Evidence | Phase that addresses it |
|---|---|---|---|
| W1 | `_resolve_path` duplicated in 3 modules (`file_ops`, `project`, `edit_ops`) | grep: 3 identical definitions | Phase 1/3 (shared runtime utils) |
| W2 | `nodes.py` is a ~1100-line god module: graph logic, LLM prompting, approval UI, path extraction, formatting helpers all together | §3 inventory | Phase 3 (`runtime/` package) |
| W3 | No normalized tool-result envelope: tools return ad-hoc dicts (`content`/`lines`/`matches`/`entries`/`success`/`valid`...); callers guess keys (`result.get("success", result.get("error") is None)` in `agent_loop`) | `tools/*.py`, `nodes.py:agent_loop` | Phase 1 req. 8 |
| W4 | No argument validation against registry schemas before dispatch; malformed tool-call JSON silently becomes `{}` | `agent_loop`, `registry.dispatch` | Phase 1 req. 6–7, Phase 2 req. 7–8 |
| W5 | LLM exposed to all 16 read-only tools at once; no categories, no curated starter set | `registry.openai_tools(read_only_only=True)` | Phase 1 req. 10 + starter set |
| W6 | `prepare_next_task` hand-resets ~15 fields; new state fields are easily forgotten (already happened historically with `deleted_paths`) | `nodes.py:prepare_next_task` | Phase 3 (`session.py`) |
| W7 | `dependency_info` is an untyped dict smuggling structured data (`input_category`, `structure`, `config_files`, `target_file`) | `state.py`, `inspect_project` | Phase 5 |
| W8 | Permission denials in the approval flow are terminal prints, not structured results the LLM can react to; no secret-file/protected-path denial rules | `request_approval`, `permissions.py` | Phase 4 |
| W9 | `run_command` uses `shell=True` with a denylist only; no allowlist of safe commands, no per-mode command gating in the loop (loop is read-only today, but Phase 3 writes will need it) | `terminal.py`, `permissions.py` | Phase 3/4 |
| W10 | Context: no language/framework/package-manager detection, no Git status, no conversation-history management or compaction; instructions are truncated blindly | `context.py`, `inspect_project` | Phase 5 |
| W11 | No agent modes: permission modes exist, but Build/Plan/Explore/Review tool filtering does not | `permissions.py` (modes ≠ agent modes) | Phase 6 (done) |
| W12 | Verification lacks lint/format step and diff inspection; recovery is retry-to-propose only | `validate_changes` | Phase 8 |
| W13 | `route_after_analyze` returns `inspect_project` on both branches (dead conditional); `retry_or_finish` node is defined but not wired into the graph | `edges.py`, `builder.py` | Phase 3 cleanup |
| W14 | Encoding/line-endings not preserved on writes; rollback is manual `.bak` rename only | `edit_ops._write_validated` | Phase 7 |

> **Phase 5 update:** the `context/` package implements project discovery
> (`project.py`: languages, frameworks, package managers, config files,
> structure, important directories, test/build commands, read-only Git
> status), untrusted instruction loading (`instructions.py`), symbol-based
> relevant-code retrieval with imports/local dependencies (`retrieval.py`),
> and token-aware history/tool-result compaction (`compaction.py`). The graph
> stores a typed project profile, retrieved code, inspected files, context
> token estimate, and compaction count on `AgentState`. Runtime messages are
> compacted near the budget while preserving the system prompt, original user
> request, recent turns, user constraints, files, pending work, approvals,
> tests, and execution status. See `UPGRADE_PROGRESS.md` row 8 and
> `tests/test_context_engineering.py`.

> **Phase 6 update:** `modes.py` defines the `build`, `plan`, `explore`, and
> `review` agent modes, their curated model tool surfaces, permission-relevant
> capabilities, and prompt guidance. Agent modes are separate from permission
> modes (`ask` / `auto` / `readonly`): the permission engine rejects disallowed
> capabilities with rule `agent_mode` before overrides/session allowlists, and
> the runtime independently enforces the mode and filters offered tools as
> defense in depth. Plan/Explore are read-only and cannot execute commands;
> Review can inspect Git diffs and run permitted validation checks but cannot
> modify files; Build keeps the existing permission-gated workflow. Non-build
> modes skip the modification approval prompt, route around edit generation and
> application, preserve the mode across tasks, and print the mode output in the
> final report. See `UPGRADE_PROGRESS.md` row 9 and `tests/test_agent_modes.py`.

> **Phase 7 update:** all gaps above are implemented. `tools/path_utils.py`
> resolves every file/search/project/format/Git path against the approved
> project root, rejecting traversal, outside absolute paths, and
> symlink/junction escapes (`resolve_project_path`, `is_within_base`);
> deletion preserves links and removes only the link itself. `tools/text_io.py`
> preserves UTF-8/BOM, UTF-16/UTF-32 BOM, cp1252/latin-1 fallback, and newline
> style with atomic writes. `tools/edit_ops.py` validates the target and
> pre-write syntax, creates numbered backups without overwriting earlier
> copies, returns a unified diff, re-validates after write/formatting and
> restores exact previous bytes on post-write validation failure, and records
> exact before/after bytes in the session `ChangeJournal`
> (`tools/change_tracker.py`). Rollback runs in reverse order and reports
> conflicts instead of overwriting later user edits; failed apply batches roll
> back only their own changes; the final report shows validation errors,
> tracked changes, and the rollback strategy. `tools/git_ops.py` adds
> `git_status`, `git_diff`, `git_log`, and approval-gated `git_restore` using
> argument-list subprocess calls, project-scoped path validation, `.git`
> protection, and session-journal verification; whole-project restores and
> discarding unrelated user changes are refused unless explicitly allowed.
> The runtime blocks mutating tools in a dirty repository until Git inspection
> succeeds, and the agent prompt forbids automatic commit/push or discarding
> unrelated changes. `git commit`/`push`/`merge`/`rebase`/`tag` are classified
> as potentially destructive. See `UPGRADE_PROGRESS.md` row 10,
> `tests/test_file_safety.py`, and `tests/test_git_ops.py`.

> **Phase 8 update:** `verification.py` implements the verification lifecycle:
> inspect modified files, generate a diff from the change journal, run syntax
> checks, run the project's tests (or direct execution when no suite exists),
> run explicitly configured linters/formatters, and aggregate errors. The graph
> stores structured evidence (`verification_steps`, `verification_diff`,
> `tests_executed`, `tests_status`, `lint_status`, `lint_results`). Test and
> lint success are only reported when a command actually ran and succeeded;
> missing suites/tools are reported as `not_run`/`skipped`. Failed verification
> feeds the errors, steps, and diff into the correction prompt, increments the
> bounded retry counter, and routes additional modifications back through
> approval. The final report now covers what changed, created/modified/deleted
> files, verification, tests executed and passed/failed, lint, implementation
> decisions, remaining issues, and rejected/skipped operations. See
> `UPGRADE_PROGRESS.md` row 11 and `tests/test_verification.py`.

> **Phase 9 update:** `events.py` now attaches the active session ID to every
> event (CLI `thread_id` or runtime session ID), redacts secret-named fields and
> API-key-like values, truncates oversized values, and exposes
> `emit_debug()` behind `CODING_AGENT_DEBUG`. The lifecycle is covered by
> `user_request`, `project_context_loaded`, `llm_request`/`llm_response`,
> `tool_selected`, `arguments_validated`, `permission_decision`,
> `approval_result`, `tool_execution`, `tool_result`, `verification_result`,
> `retry`/`retry_exhausted`, and `final_report`/`final_completion`. Debug events
> log observable decision inputs only (offered tool surface, selected tool,
> argument keys and content-free previews, permission inputs/outcome); model
> narration is never treated as a record of internal reasoning, and prompts,
> replies, and file contents are never logged. See `UPGRADE_PROGRESS.md`
> row 12 and `tests/test_observability.py`.

> **Phase 10 update:** LangGraph is retained as the high-level workflow
> orchestrator. Ownership is now explicit and documented in the README:
> `graph/` owns state transitions and routing, `runtime/agent_loop.py` owns the
> LLM ↔ tool conversation loop, `runtime/tool_executor.py` owns tool-call
> validation/permission/approval/execution, and `tools/` owns tool
> implementations through `ToolRegistry.execute`. The runtime does not import
> the graph or LangGraph, and the graph has exactly one entry into the runtime
> (`nodes.agent_loop` -> `run_agent_loop`). The classic approved-operation path
> is not a duplicate LLM loop; it applies a deterministic approved batch. Dead
> duplicated transition code was removed (the always-identical
> `route_after_analyze` branch is now a direct edge, and the unused
> `retry_or_finish` node was deleted since `validate_changes` +
> `route_after_validate` own the retry decision). `tests/test_architecture.py`
> enforces these boundaries.

> **Phase 12 update:** added `docs/architecture.md`, a complete architecture
> reference with diagrams covering the overall component layout, graph
> execution lifecycle, tool registry, native LLM tool calling, permission
> system, approval workflow, context management, agent modes, verification and
> recovery, plus step-by-step guides for adding a tool, adding a permission
> rule, and running tests. The README now links to it and includes quick
> extension recipes, the docs directory in the project tree, and per-module
> test instructions.

> **Phase 13 update:** added a centralized Rich-based terminal presentation
> layer with persisted semantic themes, prompt_toolkit multiline input and
> history, local slash commands, reusable approval/error/verification views,
> and color-safe non-TTY behavior. The permission engine and deletion
> confirmations remain authoritative for side effects.

## 11. Recommended implementation order (per upgrades.md)

1. **Phase 1** — registry hardening: categories + curated starter set (W5),
   schema argument validation (W4), normalized result envelope (W3),
   shared path utils (W1).
2. **Phase 2** — validate tool-call arguments in the client/loop boundary (W4).
3. **Phase 3** — extract `runtime/` (`agent_loop`, `tool_executor`, `session`);
   safeguards: per-turn tool-call cap, repeated-call/doom-loop detection,
   output truncation (partially present), structured denials (W8).
4. **Phase 4** — secret-file/protected-path rules, structured denial results,
   fuller approval display (W8, W9).
5. **Phase 5** — project detection (languages/frameworks/package managers/Git),
   conversation management + compaction (W7, W10).
6. **Phase 6** (done) — agent modes with runtime-enforced tool filtering (W11).
7. **Phase 7** (done) — Git tools, encoding preservation, session rollback (W14).
8. **Phase 8** (done) — verification lifecycle: diff inspection, lint/format,
   structured recovery (W12).
9. **Phase 9** (done) — observability: session-scoped structured events,
   redaction, and debug-mode decision metadata.
10. **Phase 10** (done) — LangGraph retained as orchestrator; explicit
    ownership boundary between graph state transitions and runtime tool
    execution, enforced by architecture tests.
11. **Phase 12** (done) — documentation: architecture reference, diagrams,
    and extension guides in `docs/architecture.md`, linked from the README.

12. **Phase 13** (done) â€” terminal UI: themes, interactive input, commands,
    approval and verification rendering, and terminal UI tests.

Preserve working functionality throughout: every phase keeps the existing
nodes/tests green and extends rather than replaces.
