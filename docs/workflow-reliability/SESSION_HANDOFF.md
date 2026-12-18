# Session Handoff

- Date: 2026-12-18
- Completed task: **T-004 — Session-safe event logging and non-fatal diagnostics**
- Task status: `DONE`
- Next task ID (not started): **T-005**

## Completed this session

- Implemented only T-004 (findings F-002 and F-009); T-001 through T-003
  remain `DONE`, T-005 through T-007 remain `PENDING`.
- Kept the documented shared `events.jsonl` path as an append-only JSONL log:
  - `reset_events()` now creates a fresh `run_id`, stores it in context, and
    appends a `run_started` marker instead of truncating the file;
  - events carry `run_id` (auto-assigned per context when no run was started)
    and the active `session_id`, keeping concurrent/interleaved tasks
    attributable;
  - full lines are appended under a thread lock plus a cross-process file lock
    (Windows `msvcrt` / POSIX `fcntl`) using unbuffered binary append and a
    short-write check;
  - added `current_run_id()` and `last_logging_error()` status helpers while
    preserving existing session-ID APIs.
- Made logging failures non-fatal and observable:
  - `emit_event` catches serialization/redaction/write exceptions and never
    raises into the agent loop;
  - the first failure is recorded in `last_logging_error()` and printed once to
    stderr; subsequent failures stay quiet for the process.
- Hardened `read_events()` with per-line UTF-8 decoding and JSON parsing:
  blank lines, malformed JSON, non-object JSON, and invalid UTF-8 are skipped;
  read errors return an empty list.
- Updated README event-log documentation, config/nodes comments, and ADR-009.
- Added `tests/test_event_logging.py` (7 tests):
  - reset run markers preserve prior/unrelated events and produce distinct runs;
  - concurrent threads append complete attributed lines;
  - concurrent OS processes append without clobbering or interleaving;
  - `read_events()` parsing/error tolerance;
  - simulated read-only failure warns once, exposes status, leaks no fields,
    and does not raise;
  - log path that is a directory is non-fatal;
  - successful logging leaves diagnostic status empty.
- Extended `tests/test_packaging.py` installed-startup check to verify emitted
  JSONL records are valid objects with `type`/`run_id` and no logging warning.

## Files changed

Modified:
- `src/coding_agent/events.py`
- `src/coding_agent/config.py`
- `src/coding_agent/graph/nodes.py`
- `tests/test_packaging.py`
- `README.md`
- `docs/workflow-reliability/ARCHITECTURE_DECISIONS.md`
- `docs/workflow-reliability/FINDINGS.md`
- `docs/workflow-reliability/PROGRESS.md`
- `docs/workflow-reliability/TEST_MATRIX.md`
- `docs/workflow-reliability/SESSION_HANDOFF.md`

Created:
- `tests/test_event_logging.py`

No earlier task files were reverted; T-005 was not started.

## Tests executed and actual results

1. `uv run python -m unittest tests.test_event_logging tests.test_observability -v`
   - **OK — Ran 15 tests in 3.758s.**
2. Combined targeted run:
   `uv run python -m unittest tests.test_agent_modes tests.test_event_logging tests.test_observability tests.test_llm_output tests.test_workflow_outcomes tests.test_task_state_reset tests.test_cli_loop tests.test_architecture tests.test_conversation_routing tests.test_validation_loop tests.test_file_safety -v`
   - **OK — Ran 120 tests in 11.153s (skipped=2).**
3. `uv run python -m unittest tests.test_packaging -v`
   - **OK — Ran 6 tests in 22.019s**
   - Includes isolated wheel build/install and installed CLI startup checks.
4. `uv run python -m unittest discover -s tests`
   - **Ran 372 tests in 55.227s — FAILED (failures=5, skipped=2)**;
     365 passed.
   - The 5 failures are only the pre-existing `tests/test_ui.py` baseline
     failures (`test_composer_rows_are_responsive_and_capped`,
     `test_composer_window_stays_content_sized_and_centered`,
     `test_main_composer_frame_and_slash_completion`,
     `test_terminal_enter_submits_and_control_enter_inserts_newline`,
     `test_header_shows_exit_options_and_commands`), also reproduced at
     baseline commit `36ae1a0` in T-001. All non-UI suites pass.

## Remaining issues / follow-ups

- Pre-existing `tests/test_ui.py` console/terminal-width failures (5) in this
  non-console environment; unrelated to T-004, not addressed.
- Existing custom-order global prompt-mode pollution: running CLI/observability
  suites before `test_agent_modes` in a custom order can fail mode tests;
  full discover order is unaffected.
- Open findings for later tasks:
  - F-006/F-008 (retry config/observability) → T-005
  - F-007 (`@mention` base dir) → T-006
  - F-011 (unbounded operation prompt) → T-007

## Next task

**T-005 — Wire retry configuration and emit retry metadata** (`PENDING`).
Do not start it in the T-004 session. Review `IMPLEMENTATION_PLAN.md` and
`FINDINGS.md` before beginning in a new session.
