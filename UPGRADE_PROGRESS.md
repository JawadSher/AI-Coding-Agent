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
| 3 | §3 Main Objective (dynamic tool-calling vision) | pending | Vision statement; realized by Phases 1–3. |
| 4 | Phase 1 — Centralized Tool Registry | partial | `src/coding_agent/tools/registry.py` exists (25 tools, schemas, risk, dispatch). Gaps vs spec: no per-tool argument validation against schema, no result normalization envelope, no tool categories, LLM currently exposed to all read-only tools instead of the curated 10-tool starter set. |
| 5 | Phase 2 — Native LLM Tool Calling | partial | `LLMClient.chat_with_tools` exists in `src/coding_agent/llm.py` with retry. Gaps: no argument validation against registry schemas, no malformed-tool-call handling beyond JSON fallback in the loop node. |
| 6 | Phase 3 — Dynamic Agent Execution Loop | partial | Bounded loop exists as `agent_loop` node in `src/coding_agent/graph/nodes.py` (max 8 steps, read-only tools, graceful fallback). Gaps vs spec: no dedicated `runtime/` package (`agent_loop.py`/`tool_executor.py`/`session.py`), no max-tool-calls-per-turn, no doom-loop/repeated-call detection, no parallel execution, no cancellation, loop cannot yet perform write operations through permissions. |
| 7 | Phase 4 — Permission and Approval Engine | partial | `src/coding_agent/permissions.py` exists (allow/ask/deny, ask/auto/readonly modes, dangerous-command denylist, typed DELETE confirmations, session allowlist field). Gaps vs spec: no structured denial result returned to the LLM, no `.env`/secret-file read denial, no protected-path rules, approval UI lacks full argument display, no saved-rules persistence. |
| 8 | Phase 5 — Project Context Engineering | partial | `src/coding_agent/context.py` exists (AGENTS.md/CLAUDE.md/README instructions, `@mentions`, token-budget truncation). Gaps vs spec: no language/framework/package-manager detection, no Git status in context, no conversation-history management, no compaction/summarization of older interactions. |
| 9 | Phase 6 — Agent Modes (Build/Plan/Explore/Review) | pending | Not implemented. Permission modes (ask/auto/readonly) exist but are not agent modes; no per-mode tool filtering. |
| 10 | Phase 7 — File Operations & Change Safety + Git tools | partial | Path validation, backups (`.coding-agent.bak`), syntax validation, diffs exist in `tools/edit_ops.py`. Gaps vs spec: no `git_status`/`git_diff`/`git_log`/`git_restore` tools, no encoding/line-ending preservation guarantee, no session-scoped rollback (backup only). |
| 11 | Phase 8 — Verification and Recovery lifecycle | partial | `validate_changes` node exists (syntax checks, tests, direct execution, retry limit). Gaps vs spec: no lint/format verification step, no diff inspection in verification, no structured recovery loop beyond retry-to-propose. |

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
