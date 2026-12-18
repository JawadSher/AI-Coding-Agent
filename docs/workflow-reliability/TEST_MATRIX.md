# Test Matrix

Last updated: 2026-12-18 (after T-001)

## Latest execution results

### Full suite (T-001)

Command:

```bash
uv run python -m unittest discover -s tests
```

Result: **Ran 342 tests in 82.317s — FAILED (failures=5, skipped=2)**.
335 tests passed. The only 5 failures are in `tests/test_ui.py`:

- `PromptTests.test_composer_rows_are_responsive_and_capped`
- `PromptTests.test_composer_window_stays_content_sized_and_centered`
- `PromptTests.test_main_composer_frame_and_slash_completion`
- `PromptTests.test_terminal_enter_submits_and_control_enter_inserts_newline`
- `RenderTests.test_header_shows_exit_options_and_commands`

Baseline check: a detached worktree at `HEAD` (`36ae1a0`, before T-001) ran
`python -m unittest tests.test_ui` with the same interpreter/environment and
produced the identical 5 failures (23 tests, 5 failures). These are
pre-existing console/terminal-width environment failures, unrelated to T-001.

### Targeted checks (T-001)

- `uv run python -m unittest tests.test_llm_output` → **OK** (9 tests).
- `uv run python -m unittest tests.test_agent_modes` → **OK** (25 tests).
- Full discover run above confirmed all non-UI suites pass; a combined custom
  ordering run can surface existing global prompt-mode test pollution if
  `test_cli_loop` runs before `test_agent_modes` (discover order avoids it).
- `rg -n "RESPONSE_LOG_PATH|response\.md|response_log|reset_response_log|append_response|start_streamed_response|append_stream_chunk|finish_streamed_response" src -S`
  → no matches.
- `Test-Path src\coding_agent\response_log.py` → `False`;
  `Test-Path response.md` → `False`.

## Existing regression coverage (baseline)

| Area | Behavior / scenario | Test location | Expected | Status |
|---|---|---|---|---|
| Architecture | Runtime/graph/LangGraph ownership boundary | `tests/test_architecture.py` | Pass | Pass (full suite) |
| Observability | Event log emission, redaction, debug mode, lifecycle | `tests/test_observability.py` | Pass | Pass (full suite) |
| LLM output | Streaming stays off terminal; operation/approval filtering | `tests/test_llm_output.py` | Pass | Pass (9 tests) |
| LLM tool calling | Native tool call normalization, schema validation, streaming callbacks | `tests/test_llm_tools.py` | Pass | Pass (full suite) |
| CLI loop | Closed input exits safely; fresh state per task; continuous loop | `tests/test_cli_loop.py` | Pass | Pass (full suite) |
| Conversation routing | Conversation vs project routing and direct response | `tests/test_conversation_routing.py` | Pass | Pass (full suite) |
| Agent modes | Mode restrictions and full-graph plan mode | `tests/test_agent_modes.py` | Pass | Pass (25 tests) |
| Verification | Validation lifecycle and final report evidence | `tests/test_verification.py` | Pass | Pass (full suite) |
| Packaging | Isolated install/startup, config precedence, assets | `tests/test_packaging.py` | Pass | Pass (full suite) |
| Agent loop | Bounded dynamic tool loop behavior | `tests/test_agent_loop.py` | Pass | Pass (full suite) |
| Runtime | Tool execution gates, parallelism, parser/validation | `tests/test_runtime.py` | Pass | Pass (full suite) |
| Context engineering | Discovery, retrieval, compaction | `tests/test_context_engineering.py` | Pass | Pass (full suite) |
| Validation loop | Retry/next-task/prepare state behavior | `tests/test_validation_loop.py` | Pass | Pass (full suite) |
| UI (pre-existing baseline failures) | Composer/header rendering in this non-console test environment | `tests/test_ui.py` | 5 baseline failures at `36ae1a0` | Fail (same 5 as baseline) |

## T-001 behavior coverage (new/changed)

| ID | Behavior / requirement | Test location | Expected | Status |
|---|---|---|---|---|
| T1-01 | `response_log` module and `RESPONSE_LOG_PATH` no longer exist | `tests/test_llm_output.py::LegacyResponseLogRemovalTests::test_response_log_module_and_config_path_are_removed` | `find_spec(...) is None`; config lacks constant; no node reset attr | Pass |
| T1-02 | Normal `chat`, `structured_chat`, `chat_with_tools`, and streamed `stream_chat` create no `response.md` in the working directory | `tests/test_llm_output.py::LegacyResponseLogRemovalTests::test_llm_calls_do_not_create_response_md` | No `response.md`; expected responses returned; streaming callback intact | Pass |
| T1-03 | Pre-existing stale `response.md` is not modified or reset by `user_input` | `tests/test_llm_output.py::LegacyResponseLogRemovalTests::test_user_input_leaves_existing_response_md_untouched` | File bytes unchanged | Pass |
| T1-04 | `user_input` still resets and writes structured events (no reliance on removed reset) | `tests/test_observability.py::EventLogTests::test_user_input_records_request_and_run_approval` | Event log contains request/approval events | Pass (full suite) |
| T1-05 | CLI loop no longer calls a response-log reset; still invokes graph per task | `tests/test_cli_loop.py::CliLoopTests::test_main_returns_to_a_fresh_task_after_completion` | `graph.invoke` called twice; passes without removed patch | Pass (full suite) |
| T1-06 | Conversation routing tests run without patching removed symbol | `tests/test_conversation_routing.py` (`UserInputRoutingTests`, integration graph test) | Pass | Pass (full suite) |
| T1-07 | Plan mode full graph runs without removed patch | `tests/test_agent_modes.py::AgentModeGraphTests::test_full_graph_plan_mode_never_writes_or_prompts_for_approval` | Pass | Pass (25 tests) |
| T1-08 | Final report names only `events.jsonl` and never `response.md` | `tests/test_verification.py::FinalReportTests::test_report_never_claims_tests_passed_when_none_ran` | Contains `Full details: events.jsonl`; not `response.md` | Pass (full suite) |
| T1-09 | Installed CLI startup does not create `response.md`; does create `events.jsonl` | `tests/test_packaging.py::IsolatedToolTests::test_installed_version_help_and_startup_from_any_directory` | `response.md` absent; `events.jsonl` present | Pass (full suite) |
| T1-10 | Full suite passes after changes (except recorded baseline UI failures) | `uv run python -m unittest discover -s tests` | No new failures beyond baseline | Pass with 5 baseline `test_ui` failures |
| T1-11 | No stale active references to `RESPONSE_LOG_PATH`, `response.md`, or `response_log` in source/tests/active docs | `rg` verification | Production `src/` none; tests only assert absence; README only states no transcript is created; tracking/history docs retain context | Pass (with documented exceptions) |

## Future task coverage (planned)

| Task | Required new tests | Status |
|---|---|---|
| T-002 | Explicit route per loop/proposal/apply outcome; no extra solution/edit LLM calls after stopped loop with no changes; all modes | `PENDING` |
| T-003 | Multi-sub-task stale `dependency_info`/target_file regression; session-wide fields preserved | `PENDING` |
| T-004 | Concurrent/session event retention; read-only log failure non-fatal diagnostic | `PENDING` |
| T-005 | `MAX_RETRIES` wiring; LLM retry metadata events on transient success/exhaustion | `PENDING` |
| T-006 | Mentions resolved from different cwd against target project; boundary/secret skips | `PENDING` |
| T-007 | Oversized inputs to operation-generation prompt stay within budget with truncation marker | `PENDING` |
