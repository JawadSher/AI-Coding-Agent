# Session Handoff

- Date: 2026-12-18
- Completed task: **T-003 — Reset per-task workflow state safely between sub-tasks**
- Task status: `DONE`
- Next task ID (not started): **T-004**

## Completed this session

- Implemented only T-003 (finding F-003); T-001 and T-002 remain `DONE`,
  T-004 through T-007 remain `PENDING`.
- Added an authoritative `AgentState` field inventory in `state.py`:
  - `SESSION_SCOPED_FIELDS` preserves only:
    - session configuration/permissions: `agent_mode`, `permission_mode`,
      `max_retries`, `session_allowlist`;
    - session rollback journal: `change_journal`, `change_summary`;
    - remaining sub-task queue: `pending_tasks`.
  - `TASK_SCOPED_FIELDS` is computed as every other `AgentState` field.
  - Added `initial_task_state()` to build CLI initial dictionaries from model
    defaults and `reset_task_state()` to reset every per-task field in place
    from a fresh model instance.
- Centralized state construction:
  - `cli.create_initial_state()` now calls `initial_task_state(...)` with
    configured `permission_mode`/`agent_mode` instead of duplicating defaults.
  - `nodes.prepare_next_task()` now calls `reset_task_state()` instead of a
    manual reset list, then sets the next task request, status, and boundary
    summary.
  - `dependency_info` (including `target_file` and stale discovery entries)
    and all other per-task state are cleared between sub-tasks.
  - Classified `created_files`, `rejected_operations`, and
    `skipped_operations` as per-task fields and reset them; session change
    history remains in `change_journal`/`change_summary`.
- Added `tests/test_task_state_reset.py` (7 tests):
  - field inventory coverage and exact session-scoped set;
  - exhaustive per-task reset with session object preservation;
  - `prepare_next_task()` stale `dependency_info`/task-state regression;
  - multi-sub-task validation loop (`route_after_validate` →
    `prepare_next_task` → `inspect_project`) proving no inherited target file
    or discovery entries;
  - CLI initial-state model-default coverage and independent mutable
    containers;
  - full-graph two-sub-task test proving stale `target_file`/`input_category`
    do not leak, session allowlist/change summary persist, and loop LLM calls
    stay bounded.
- Added ADR-008 and updated `PROGRESS.md`, `FINDINGS.md` mapping,
  `TEST_MATRIX.md`, and this handoff.

## Files changed

Modified:
- `src/coding_agent/state.py`
- `src/coding_agent/cli.py`
- `src/coding_agent/graph/nodes.py`
- `docs/workflow-reliability/PROGRESS.md`
- `docs/workflow-reliability/FINDINGS.md`
- `docs/workflow-reliability/TEST_MATRIX.md`
- `docs/workflow-reliability/SESSION_HANDOFF.md`
- `docs/workflow-reliability/ARCHITECTURE_DECISIONS.md`
- `docs/architecture.md` (state inventory/helper note)

Created:
- `tests/test_task_state_reset.py`

No earlier task files were reverted; T-004 was not started.

## Tests executed and actual results

1. `uv run python -m unittest tests.test_task_state_reset -v`
   - **OK — Ran 7 tests in 0.714s.**
2. Combined targeted run:
   `uv run python -m unittest tests.test_task_state_reset tests.test_validation_loop tests.test_agent_modes tests.test_workflow_outcomes tests.test_file_safety tests.test_cli_loop tests.test_verification tests.test_observability tests.test_architecture tests.test_conversation_routing tests.test_context_engineering tests.test_target_file_extraction`
   - **OK — Ran 138 tests in 8.619s (skipped=2).**
3. `uv run python -m unittest discover -s tests`
   - **Ran 365 tests in 52.029s — FAILED (failures=5, skipped=2)**;
     358 passed.
   - The 5 failures are only the pre-existing `tests/test_ui.py` baseline
     failures (`test_composer_rows_are_responsive_and_capped`,
     `test_composer_window_stays_content_sized_and_centered`,
     `test_main_composer_frame_and_slash_completion`,
     `test_terminal_enter_submits_and_control_enter_inserts_newline`,
     `test_header_shows_exit_options_and_commands`), also reproduced at
     baseline commit `36ae1a0` in T-001. All non-UI suites pass.

## Remaining issues / follow-ups

- Pre-existing `tests/test_ui.py` console/terminal-width failures (5) in this
  non-console environment; unrelated to T-003, not addressed.
- Existing custom-order global prompt-mode pollution if `test_cli_loop` runs
  before `test_agent_modes`; discover order is unaffected.
- Open findings for later tasks:
  - F-002/F-009 (session-safe event retention and non-fatal diagnostics) → T-004
  - F-006/F-008 (retry config/observability) → T-005
  - F-007 (`@mention` base dir) → T-006
  - F-011 (unbounded operation prompt) → T-007

## Next task

**T-004 — Session-safe event logging and non-fatal diagnostics** (`PENDING`).
Do not start it in the T-003 session. Review `IMPLEMENTATION_PLAN.md` and
`FINDINGS.md` before beginning in a new session.
