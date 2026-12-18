# Session Handoff

- Date: 2026-12-18
- Completed task: **T-002 — Explicit workflow outcomes and bounded loop fallback**
- Task status: `DONE`
- Next task ID (not started): **T-003**

## Completed this session

- Implemented only T-002 (findings F-004 and F-005); T-001 remains `DONE`,
  T-003 through T-007 remain `PENDING`.
- Added explicit typed workflow outcomes:
  - `state.py`: `AgentLoopOutcome` (`pending`, `skipped`, `completed`, `limit`,
    `doom_loop`, `cancelled`, `failed`), `ProposalOutcome`
    (`pending`, `proposed`, `failed`), `ApplyOutcome` (`pending`, `applied`,
    `already_applied`, `failed`, `not_approved`, `read_only`) plus literal
    typed `AgentState` fields.
  - `runtime/agent_loop.py`: typed `AgentLoopStatus` for runtime result
    statuses and stopped-loop event payloads, exported from `runtime`.
  - Preserved `execution_status` as the human-readable display/event status;
    it is no longer parsed for graph routing.
- Updated graph nodes (`graph/nodes.py`):
  - `agent_loop` records explicit outcomes for disabled/skipped, LLM client
    initialization failure, runtime `llm_error`/`invalid_response` (failed),
    completed, step limit, doom loop, and cancellation; stopped loops with no
    findings get a partial-findings/status message.
  - `propose_solution` records proposed/failed outcomes.
  - `apply_changes` records read-only, not-approved, already-applied, failed,
    and applied outcomes without changing rollback, receipt, or permission
    behavior.
  - `prepare_next_task` resets the three outcomes to `pending`.
  - `cli.create_initial_state()` initializes the three outcomes to `pending`.
- Replaced `execution_status` prefix routing in `graph/edges.py` with
  deterministic explicit-outcome routing:
  - `pending`/`skipped` loop → `propose_solution` fallback.
  - `failed` loop → `final_report`.
  - `completed` loop: Build with changes → `validate_changes`; Build no-change
    answer with findings → `final_report`; Build no-change with no findings →
    `propose_solution`; non-Build modes → `propose_solution` (preserves
    plan/explore/review proposal behavior).
  - `limit`/`doom_loop`/`cancelled`: changed files/paths → `validate_changes`,
    no changes → `final_report` with no proposal or edit-generation LLM calls.
  - Proposal: only Build + `proposed` → `request_approval`; all other
    outcomes/modes → `final_report`.
  - Apply: only Build + `applied`/`already_applied` → `validate_changes`; all
    other outcomes/modes → `final_report`.
- Added `tests/test_workflow_outcomes.py` (16 tests):
  - routing unit tests for every agent-loop, proposal, and apply outcome;
  - evidence that stale `execution_status` strings do not affect routing;
  - proposal/apply node outcome assertions;
  - scripted full-graph tests across build/plan/explore/review modes;
  - LLM call-count tests proving `max_steps`, `doom_loop`, cancellation, and
    failure do not trigger proposal or edit-generation LLM calls; and
    `max_steps` with applied changes routes to validation.
- Extended `tests/test_agent_loop.py` outcome assertions and updated fixture
  states in `tests/test_conversation_routing.py` and
  `tests/test_agent_modes.py` to declare explicit outcomes.
- Added ADR-007 and updated `PROGRESS.md`, `FINDINGS.md` mapping,
  `TEST_MATRIX.md`, and this handoff.

## Files changed

Modified:
- `src/coding_agent/state.py`
- `src/coding_agent/graph/edges.py`
- `src/coding_agent/graph/nodes.py`
- `src/coding_agent/runtime/agent_loop.py`
- `src/coding_agent/runtime/__init__.py`
- `src/coding_agent/cli.py`
- `tests/test_agent_loop.py`
- `tests/test_conversation_routing.py`
- `tests/test_agent_modes.py`
- `docs/workflow-reliability/PROGRESS.md`
- `docs/workflow-reliability/FINDINGS.md`
- `docs/workflow-reliability/TEST_MATRIX.md`
- `docs/workflow-reliability/SESSION_HANDOFF.md`
- `docs/workflow-reliability/ARCHITECTURE_DECISIONS.md`

Created:
- `tests/test_workflow_outcomes.py`

No T-001 files were reverted; T-003 was not started.

## Tests executed and actual results

1. `uv run python -m unittest tests.test_workflow_outcomes -v`
   - **OK — Ran 16 tests in 3.788s.**
2. Combined targeted run:
   `uv run python -m unittest tests.test_architecture tests.test_conversation_routing tests.test_agent_modes tests.test_agent_loop tests.test_runtime tests.test_verification tests.test_permission_engine tests.test_observability tests.test_llm_output tests.test_workflow_outcomes`
   - **OK — Ran 153 tests in 8.311s.**
3. `uv run python -m unittest discover -s tests`
   - **Ran 358 tests in 57.727s — FAILED (failures=5, skipped=2)**;
     353 passed.
   - The 5 failures are only the pre-existing `tests/test_ui.py` baseline
     failures (`test_composer_rows_are_responsive_and_capped`,
     `test_composer_window_stays_content_sized_and_centered`,
     `test_main_composer_frame_and_slash_completion`,
     `test_terminal_enter_submits_and_control_enter_inserts_newline`,
     `test_header_shows_exit_options_and_commands`), also reproduced at
     baseline commit `36ae1a0` in T-001. All non-UI suites pass.

## Remaining issues / follow-ups

- Pre-existing `tests/test_ui.py` console/terminal-width failures (5) in this
  non-console environment; unrelated to T-002, not addressed.
- Existing custom-order global prompt-mode pollution if `test_cli_loop` runs
  before `test_agent_modes`; discover order is unaffected and new full-graph
  tests patch mode override explicitly.
- Open findings for later tasks:
  - F-003 (stale per-sub-task state) → T-003
  - F-002/F-009 (event log retention and non-fatal diagnostics) → T-004
  - F-006/F-008 (retry config/observability) → T-005
  - F-007 (`@mention` base dir) → T-006
  - F-011 (unbounded operation prompt) → T-007

## Next task

**T-003 — Reset per-task workflow state safely between sub-tasks** (`PENDING`).
Do not start it in the T-002 session. Review `IMPLEMENTATION_PLAN.md` and
`FINDINGS.md` before beginning in a new session.
