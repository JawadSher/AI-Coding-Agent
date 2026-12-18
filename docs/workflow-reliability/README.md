# Workflow Reliability Tracking

This directory is the mandatory tracking system for reliability work on HashCode.
It records the architectural audit, verified findings, the ordered implementation
plan, per-task progress, architecture decisions, test coverage, and the handoff
state between sessions.

## Rules

1. **Audit before code.** Verify behavior in the actual implementation before
   changing anything. Distinguish confirmed defects from weaknesses or
   preferences.
2. **One task per session.** Implement only the first planned `PENDING` or
   `IN_PROGRESS` task. Do not implement later tasks in the same session.
3. **Minimal, scoped changes.** Preserve the existing architecture: LangGraph
   workflow orchestration, the dedicated runtime tool loop, the central
   permission engine and approval flow, the tool registry, project boundaries,
   the Windows CLI, and existing test coverage.
4. **Update tracking docs as part of each task.** Update `PROGRESS.md`,
   `TEST_MATRIX.md`, `FINDINGS.md` (finding status mapping), and
   `SESSION_HANDOFF.md` before stopping.
5. **Run real checks.** Run `uv run python -m unittest discover -s tests` and
   report the actual result. Never claim a test passed without executing it.
6. **Stop after one task.** Report what changed, files changed, tests run,
   actual test results, remaining issues, and the next task ID.

## Status values

| Status | Meaning |
|---|---|
| `PENDING` | Task is planned and not yet started. |
| `IN_PROGRESS` | Task is partially implemented or being verified. |
| `DONE` | Implementation and required checks completed and recorded. |
| `BLOCKED` | Task cannot proceed without a decision or external change; blocker is recorded. |

## Files

| File | Purpose |
|---|---|
| `README.md` | This workflow, statuses, and rules. |
| `FINDINGS.md` | Verified Phase 0 audit findings with evidence and proposed fixes. |
| `IMPLEMENTATION_PLAN.md` | Ordered tasks with objectives, requirements, dependencies, acceptance criteria, and required tests. |
| `PROGRESS.md` | Task status table and execution log. |
| `ARCHITECTURE_DECISIONS.md` | Decisions that constrain implementation and future work. |
| `TEST_MATRIX.md` | Behavior/test coverage matrix and latest execution results. |
| `SESSION_HANDOFF.md` | Current handoff: completed task, changed files, checks, remaining issues, next task. |

## Task-to-finding flow

- Findings are discovered in Phase 0 (`FINDINGS.md`) and mapped to tasks in
  `IMPLEMENTATION_PLAN.md`.
- Tasks are executed strictly in listed order unless a dependency is changed
  and recorded in `ARCHITECTURE_DECISIONS.md`.
- After each task, `PROGRESS.md` and `SESSION_HANDOFF.md` identify the next
  task ID. Do not start it in the same session.

## Verification commands

```bash
uv run python -m unittest discover -s tests
```

Targeted suites can be run while developing, for example:

```bash
uv run python -m unittest tests.test_observability tests.test_llm_output
```
