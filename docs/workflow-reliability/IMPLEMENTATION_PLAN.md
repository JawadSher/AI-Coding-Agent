# Implementation Plan

Tasks are executed in order. Status values are `PENDING`, `IN_PROGRESS`,
`DONE`, or `BLOCKED`. Only the first incomplete task may be worked on in a
session.

---

## T-001 — Phase 1: Remove legacy `response.md` transcript logging

- **Task ID:** T-001
- **Priority:** P0
- **Objective:** Remove the obsolete `response.md` Markdown prompt/response
  transcript completely. Structured `events.jsonl` logging remains the only
  persistent run log.
- **Affected modules:**
  - `src/coding_agent/response_log.py` (delete)
  - `src/coding_agent/config.py`
  - `src/coding_agent/llm.py`
  - `src/coding_agent/cli.py`
  - `src/coding_agent/graph/nodes.py`
  - `src/coding_agent/paths.py`
  - `src/coding_agent/ui/components.py`
  - `.gitignore`
  - `README.md`, `docs/architecture-assessment.md`
  - `tests/test_observability.py`, `tests/test_llm_output.py`,
    `tests/test_llm_tools.py`, `tests/test_cli_loop.py`,
    `tests/test_conversation_routing.py`, `tests/test_agent_modes.py`,
    `tests/test_verification.py`, `tests/test_packaging.py`
  - generated root `response.md` artifact (delete)
- **Implementation requirements:**
  1. Delete `src/coding_agent/response_log.py` entirely.
  2. Remove `RESPONSE_LOG_PATH` and its comment from `config.py`.
  3. Remove imports and calls to `response_log` helpers from `llm.py`,
     `cli.py`, and `graph/nodes.py`; keep terminal streaming callbacks, event
     emission, `reset_events()`, and LLM retry behavior unchanged.
  4. Update `paths.py` docstring and the final-report UI footer so only
     `events.jsonl` is named.
  5. Update all active README/docs references, uninstall text, and gitignore
     entry. Historical upgrade documents are left untouched as history.
  6. Remove generated root `response.md` artifact.
  7. Replace tests that patched removed symbols with tests for the new
     behavior: no `response.md` is created or modified by normal, structured,
     streamed, tool-calling, CLI, or user-input flows, while `events.jsonl`
     still records events.
- **Dependencies:** None (first task).
- **Acceptance criteria:**
  - No production `src/` / UI / active-doc references to `response_log`,
    `RESPONSE_LOG_PATH`, or `reset_response_log` remain; regression tests may
    name removed symbols only to assert their absence, and historical upgrade
    docs/tracking docs remain historical records.
  - `response.md` is not created by any code path; an existing stale
    `response.md` is not modified.
  - `events.jsonl` event logging still functions and its tests pass.
  - `uv run python -m unittest discover -s tests` passes with actual results
    recorded in `TEST_MATRIX.md` and `SESSION_HANDOFF.md`.
  - No unrelated workflow/routing/permission behavior is changed.
- **Tests required:**
  - New/updated regression tests asserting absence/untouched state of
    `response.md` across LLM and CLI flows.
  - Existing observability, conversation routing, agent mode, verification,
    packaging, runtime, and architecture suites.
  - Full `unittest discover` run and stale-reference grep.

---

## T-002 — Explicit workflow outcomes and bounded loop fallback

- **Task ID:** T-002
- **Priority:** P1
- **Objective:** Replace brittle `execution_status` prefix routing for agent
  loop/proposal/apply outcomes with explicit outcome state, and define safe
  terminal/fallback behavior for stopped agent loops (`max_steps`, `doom_loop`,
  `cancelled`) so safeguards do not trigger extra edit-generation LLM calls.
- **Affected modules:** `src/coding_agent/graph/edges.py`,
  `src/coding_agent/graph/nodes.py`, `src/coding_agent/state.py`,
  `src/coding_agent/runtime/agent_loop.py`, tests for routing/loops/modes.
- **Implementation requirements:**
  1. Introduce explicit outcome fields/enums (or documented typed values) for
     agent-loop, proposal, and apply results while preserving display status.
  2. Route every outcome explicitly: failed, cancelled, limit, doom-loop,
     completed no-change answer, validated changes.
  3. Stopped no-change loops report partial findings/status without entering
     `propose_solution`; stopped loops with applied changes go to validation.
  4. Keep `build`/`plan`/`explore`/`review` behavior and existing approval
     guarantees.
- **Dependencies:** T-001.
- **Acceptance criteria:**
  - Each loop outcome has a deterministic route and a test.
  - `max_steps`/`doom_loop` with no changes does not make extra solution/edit
    LLM calls.
  - Existing conversation, mode, and validation retry tests remain green.
- **Tests required:** Routing unit tests for every outcome; scripted-loop tests
  counting LLM calls after safeguards; full graph tests across modes; full
  `unittest discover`.

---

## T-003 — Reset per-task workflow state safely between sub-tasks

- **Task ID:** T-003
- **Priority:** P1
- **Objective:** Prevent stale `dependency_info`/`target_file` and other
  per-task fields from leaking into subsequent sub-tasks while preserving
  intentionally session-wide state (change journal, session allowlist).
- **Affected modules:** `src/coding_agent/graph/nodes.py`,
  `src/coding_agent/state.py`, `src/coding_agent/cli.py`, tests.
- **Implementation requirements:**
  1. Inventory `AgentState` fields as per-task vs session-wide.
  2. Centralize task reset/initial-state construction so CLI and
     `prepare_next_task` cannot drift.
  3. Clear `dependency_info` per task (including `target_file`) and keep only
     documented session-scoped fields.
- **Dependencies:** T-002.
- **Acceptance criteria:**
  - Multi-sub-task test where the second sub-task has no target file does not
    inherit the first target file or discovery entries.
  - Rollback journal and session allowlist still persist as intended.
- **Tests required:** State-reset unit tests; multi-task validation loop tests;
  CLI initial-state test; full `unittest discover`.

---

## T-004 — Session-safe event logging and non-fatal diagnostics

- **Task ID:** T-004
- **Priority:** P2
- **Objective:** Stop one task/process from truncating another's events in a
  shared project directory, and surface non-fatal logging failures once.
- **Affected modules:** `src/coding_agent/events.py`, `config.py`, `nodes.py`,
  tests and README event-log documentation.
- **Implementation requirements:**
  1. Define retention strategy (e.g., session/run-scoped segments or append
     with run markers) compatible with `read_events()` and docs.
  2. Use atomic writes/reset semantics and avoid truncating unrelated runs.
  3. Report first logging failure without raising into the agent loop.
- **Dependencies:** T-003.
- **Acceptance criteria:**
  - Concurrent/interleaved task events remain readable and attributable to
    sessions/runs.
  - Read-only log location does not crash; a single warning/status is exposed.
- **Tests required:** Concurrent/reset retention tests; `read_events` parsing
  tests; read-only directory failure test; packaging startup check; full suite.

---

## T-005 — Wire retry configuration and emit retry metadata

- **Task ID:** T-005
- **Priority:** P2
- **Objective:** Make `MAX_RETRIES` effective and make LLM retry attempts
  observable without logging prompts or secrets.
- **Affected modules:** `config.py`, `cli.py`, `state.py`, `llm.py`,
  `events.py`, tests.
- **Implementation requirements:**
  1. Wire `MAX_RETRIES` into initial state and state default (or remove the
     constant if not desired; keep default 5).
  2. Emit best-effort metadata-only retry events (attempt, delay, error type).
  3. Ensure retry events never break the call path.
- **Dependencies:** T-004.
- **Acceptance criteria:**
  - Changing `MAX_RETRIES` changes the effective per-task retry limit.
  - Transient retry success/failure emits observable metadata; non-transient
    errors still raise immediately.
- **Tests required:** Config/default test; LLM retry success/exhaustion tests
  with event capture; full `unittest discover`.

---

## T-006 — Resolve `@mentions` against the approved project directory

- **Task ID:** T-006
- **Priority:** P2
- **Objective:** Make mention resolution consistent with project discovery
  when cwd differs from the target project directory.
- **Affected modules:** `src/coding_agent/graph/nodes.py`, `context/`,
  `tools/path_utils.py`, tests.
- **Implementation requirements:**
  1. Resolve mentions against the resolved project directory, never launch cwd.
  2. Preserve project-boundary and secret-file skips.
- **Dependencies:** T-005.
- **Acceptance criteria:**
  - Target project outside cwd resolves `@file` correctly.
  - Path traversal/secret skips remain enforced.
- **Tests required:** Temp-project tests launched from a different cwd;
  boundary/secret tests; full `unittest discover`.

---

## T-007 — Bound classic proposal and operation-generation prompts

- **Task ID:** T-007
- **Priority:** P2
- **Objective:** Apply the context token budget to `generate_edit_operations`
  (and any other manual classic prompt) so large files/instructions cannot
  overflow the model context.
- **Affected modules:** `src/coding_agent/graph/nodes.py`,
  `src/coding_agent/context/`, tests.
- **Implementation requirements:**
  1. Route manual prompt assembly through bounded/truncated context helpers.
  2. Keep exact target content available for edits within the budget and mark
     truncation clearly.
- **Dependencies:** T-006.
- **Acceptance criteria:**
  - Oversized target/instructions produce a prompt within the configured
    budget with explicit truncation markers.
  - Scripted operation-generation tests remain green.
- **Tests required:** Oversized-input prompt-size tests; operation parsing
  tests; verification loop tests; full `unittest discover`.
