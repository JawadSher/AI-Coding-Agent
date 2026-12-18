"""T-002 regression tests for explicit workflow outcomes and loop safeguards."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import uuid
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.cli import create_initial_state
from coding_agent.graph import nodes
from coding_agent.graph.edges import (
    route_after_agent_loop,
    route_after_apply,
    route_after_propose,
)
from coding_agent.modes import BUILD, EXPLORE, PLAN, REVIEW
from coding_agent.runtime import agent_loop as runtime_agent_loop
from coding_agent.state import AgentState


def _state(mode: str = BUILD, **overrides) -> AgentState:
    values = {"agent_mode": mode}
    values.update(overrides)
    return AgentState(**values)


class WorkflowOutcomeRoutingTests(unittest.TestCase):
    def test_agent_loop_routes_every_explicit_outcome(self) -> None:
        cases = [
            (_state(agent_loop_outcome="pending"), "propose_solution"),
            (_state(agent_loop_outcome="skipped"), "propose_solution"),
            (_state(agent_loop_outcome="failed"), "final_report"),
            (
                _state(
                    agent_loop_outcome="failed", modified_files=["app.py"]
                ),
                "final_report",
            ),
            (
                _state(
                    agent_loop_outcome="completed",
                    agent_findings="The project stores one value.",
                ),
                "final_report",
            ),
            (
                _state(agent_loop_outcome="completed"),
                "propose_solution",
            ),
            (
                _state(
                    agent_loop_outcome="completed", modified_files=["app.py"]
                ),
                "validate_changes",
            ),
            (
                _state(
                    agent_loop_outcome="completed", deleted_paths=["old.py"]
                ),
                "validate_changes",
            ),
        ]
        for state, expected in cases:
            with self.subTest(outcome=state.agent_loop_outcome, expected=expected):
                self.assertEqual(route_after_agent_loop(state), expected)

        for mode in (PLAN, EXPLORE, REVIEW):
            with self.subTest(mode=mode, outcome="completed"):
                state = _state(
                    mode,
                    agent_loop_outcome="completed",
                    agent_findings="Mode findings.",
                )
                self.assertEqual(route_after_agent_loop(state), "propose_solution")

            for outcome in ("limit", "doom_loop", "cancelled"):
                with self.subTest(mode=mode, outcome=outcome):
                    stopped = _state(
                        mode,
                        agent_loop_outcome=outcome,
                        agent_findings="Partial findings.",
                    )
                    self.assertEqual(
                        route_after_agent_loop(stopped), "final_report"
                    )

    def test_safeguard_stops_validate_only_when_changes_exist(self) -> None:
        for outcome in ("limit", "doom_loop", "cancelled"):
            with self.subTest(outcome=outcome):
                unchanged = _state(
                    agent_loop_outcome=outcome,
                    agent_findings="Partial findings.",
                )
                modified = _state(
                    agent_loop_outcome=outcome,
                    modified_files=["app.py"],
                )
                deleted = _state(
                    agent_loop_outcome=outcome,
                    deleted_paths=["old.py"],
                )
                self.assertEqual(
                    route_after_agent_loop(unchanged), "final_report"
                )
                self.assertEqual(
                    route_after_agent_loop(modified), "validate_changes"
                )
                self.assertEqual(
                    route_after_agent_loop(deleted), "validate_changes"
                )

    def test_routing_uses_outcomes_instead_of_execution_status_prefixes(
        self,
    ) -> None:
        self.assertEqual(
            route_after_agent_loop(
                _state(
                    execution_status="agent_loop_complete",
                    agent_loop_outcome="limit",
                )
            ),
            "final_report",
        )
        self.assertEqual(
            route_after_agent_loop(
                _state(
                    execution_status="proposal_failed: stale",
                    agent_loop_outcome="completed",
                    modified_files=["app.py"],
                )
            ),
            "validate_changes",
        )
        self.assertEqual(
            route_after_propose(
                _state(
                    execution_status="proposal_failed: stale",
                    proposal_outcome="proposed",
                )
            ),
            "request_approval",
        )
        self.assertEqual(
            route_after_apply(
                _state(
                    execution_status="apply_error: stale",
                    apply_outcome="applied",
                )
            ),
            "validate_changes",
        )

    def test_proposal_routes_every_explicit_outcome(self) -> None:
        for mode in (BUILD, PLAN, EXPLORE, REVIEW):
            for outcome in ("pending", "proposed", "failed"):
                with self.subTest(mode=mode, outcome=outcome):
                    expected = (
                        "request_approval"
                        if mode == BUILD and outcome == "proposed"
                        else "final_report"
                    )
                    state = _state(mode, proposal_outcome=outcome)
                    self.assertEqual(route_after_propose(state), expected)

    def test_apply_routes_every_explicit_outcome(self) -> None:
        outcomes = (
            "pending",
            "applied",
            "already_applied",
            "failed",
            "not_approved",
            "read_only",
        )
        for mode in (BUILD, PLAN, EXPLORE, REVIEW):
            for outcome in outcomes:
                with self.subTest(mode=mode, outcome=outcome):
                    expected = (
                        "validate_changes"
                        if mode == BUILD and outcome in {"applied", "already_applied"}
                        else "final_report"
                    )
                    state = _state(mode, apply_outcome=outcome)
                    self.assertEqual(route_after_apply(state), expected)

    def test_initial_state_initializes_all_outcomes_as_pending(self) -> None:
        initial = create_initial_state()
        self.assertEqual(initial["agent_loop_outcome"], "pending")
        self.assertEqual(initial["proposal_outcome"], "pending")
        self.assertEqual(initial["apply_outcome"], "pending")


class ProposalAndApplyOutcomeNodeTests(unittest.TestCase):
    def test_propose_solution_records_success_and_failure(self) -> None:
        class _ChatLLM:
            def __init__(self, reply: str | Exception) -> None:
                self.reply = reply

            def chat(self, messages, **kwargs):
                if isinstance(self.reply, Exception):
                    raise self.reply
                return self.reply

        with tempfile.TemporaryDirectory() as temp_dir:
            success = AgentState(
                user_request="fix app.py", project_directory=temp_dir
            )
            with (
                patch.object(
                    nodes, "LLMClient", return_value=_ChatLLM("Proposed fix.")
                ),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                nodes.propose_solution(success)
            self.assertEqual(success.proposal_outcome, "proposed")
            self.assertEqual(success.execution_status, "solution_proposed")

            failure = AgentState(
                user_request="fix app.py", project_directory=temp_dir
            )
            with (
                patch.object(
                    nodes,
                    "LLMClient",
                    return_value=_ChatLLM(RuntimeError("provider down")),
                ),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                nodes.propose_solution(failure)
            self.assertEqual(failure.proposal_outcome, "failed")
            self.assertTrue(failure.execution_status.startswith("proposal_failed:"))

    def test_apply_changes_records_every_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            read_only = AgentState(
                agent_mode=PLAN,
                project_directory=temp_dir,
                approval_status="approved",
            )
            nodes.apply_changes(read_only)
            self.assertEqual(read_only.apply_outcome, "read_only")

            not_approved = AgentState(
                agent_mode=BUILD,
                project_directory=temp_dir,
                approval_status="pending",
            )
            nodes.apply_changes(not_approved)
            self.assertEqual(not_approved.apply_outcome, "not_approved")

            already = AgentState(
                agent_mode=BUILD,
                project_directory=temp_dir,
                approval_status="approved",
            )
            nodes.apply_changes(already)
            self.assertEqual(already.apply_outcome, "already_applied")

            failed = AgentState(
                agent_mode=BUILD,
                project_directory=temp_dir,
                permission_mode="auto",
                approval_status="approved",
                approved_operations=[
                    {
                        "operation": "CREATE_FILE",
                        "path": "broken.txt",
                        "approval_stage": "create_file",
                        "approval_reason": "test",
                    }
                ],
            )
            with redirect_stdout(io.StringIO()):
                nodes.apply_changes(failed)
            self.assertEqual(failed.apply_outcome, "failed")
            self.assertTrue(failed.execution_status.startswith("apply_error:"))
            self.assertFalse(Path(temp_dir, "broken.txt").exists())

            applied = AgentState(
                agent_mode=BUILD,
                project_directory=temp_dir,
                permission_mode="auto",
                approval_status="approved",
                approved_operations=[
                    {
                        "operation": "CREATE_FILE",
                        "path": "created.py",
                        "content": "VALUE = 1\n",
                        "approval_stage": "create_file",
                        "approval_reason": "test",
                    }
                ],
            )
            nodes.apply_changes(applied)
            self.assertEqual(applied.apply_outcome, "applied")
            self.assertTrue(Path(temp_dir, "created.py").is_file())


class _GraphLLM:
    """Scripted graph-level LLM counting loop and proposal/edit calls."""

    def __init__(
        self,
        loop_replies: list[object],
        *,
        chat_reply: str = "Mode response.",
    ) -> None:
        self.loop_replies = list(loop_replies)
        self.chat_reply = chat_reply
        self.tool_requests = 0
        self.chat_calls = 0

    def chat_with_tools(self, messages, tools, **kwargs):
        self.tool_requests += 1
        if not self.loop_replies:
            raise AssertionError("unexpected extra agent-loop LLM request")
        reply = self.loop_replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def chat(self, messages, **kwargs):
        self.chat_calls += 1
        return self.chat_reply


def _tool_reply(name: str, arguments: dict, call_id: str = "call-1") -> dict:
    return {
        "content": "",
        "tool_calls": [
            {
                "id": call_id,
                "name": name,
                "arguments": json.dumps(arguments),
            }
        ],
    }


def _invoke_graph(
    *,
    target: Path,
    fake: _GraphLLM,
    mode: str = BUILD,
    max_steps: int | None = None,
    session_factory=None,
) -> dict:
    from coding_agent.graph.builder import graph

    initial = create_initial_state()
    initial["agent_mode"] = mode
    initial["permission_mode"] = "auto"
    inputs = [str(target), "yes"] if mode == BUILD else [str(target)]
    patchers = [
        patch.object(nodes, "LLMClient", return_value=fake),
        patch.object(nodes, "prompt_input", side_effect=inputs),
        patch.object(nodes, "has_prompt_mode_override", return_value=False),
        patch.object(nodes, "reset_events"),
        patch.object(nodes, "emit_event"),
    ]
    if max_steps is not None:
        patchers.append(patch.object(nodes, "AGENT_LOOP_MAX_STEPS", max_steps))
    if session_factory is not None:
        patchers.append(
            patch(
                "coding_agent.runtime.agent_loop.AgentSession",
                side_effect=session_factory,
            )
        )
    with ExitStack() as stack:
        for patcher in patchers:
            stack.enter_context(patcher)
        stack.enter_context(redirect_stdout(io.StringIO()))
        result = graph.invoke(
            initial,
            config={
                "configurable": {"thread_id": f"test-t002-{uuid.uuid4().hex}"}
            },
        )
    if isinstance(result, dict):
        return result
    return result.model_dump()


class BoundedLoopGraphTests(unittest.TestCase):
    def test_build_completed_no_change_answer_makes_no_proposal_calls(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM(
                [{"content": "The project stores one value.", "tool_calls": []}]
            )

            result = _invoke_graph(target=target, fake=fake)

            self.assertEqual(result["agent_loop_outcome"], "completed")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(result["execution_status"], "agent_loop_complete")
            self.assertEqual(result["modified_files"], [])
            self.assertFalse(result.get("proposed_changes"))
            self.assertEqual(fake.tool_requests, 1)
            self.assertEqual(fake.chat_calls, 0)

    def test_build_completed_changes_validate_without_proposal_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM(
                [
                    _tool_reply(
                        "create_file",
                        {"path": "new.py", "content": "VALUE = 2\n"},
                    ),
                    {"content": "Created new.py.", "tool_calls": []},
                ]
            )

            result = _invoke_graph(target=target, fake=fake)

            self.assertEqual(result["agent_loop_outcome"], "completed")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(result["modified_files"], ["new.py"])
            self.assertEqual(result["validation_status"], "passed")
            self.assertTrue((Path(temp_dir) / "new.py").is_file())
            self.assertEqual(fake.tool_requests, 2)
            self.assertEqual(fake.chat_calls, 0)

    def test_non_write_modes_keep_completed_loop_proposal_behavior(self) -> None:
        for mode in (PLAN, EXPLORE, REVIEW):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp_dir:
                target = Path(temp_dir) / "app.py"
                target.write_text("VALUE = 1\n", encoding="utf-8")
                reply = f"{mode}: keep VALUE unchanged."
                fake = _GraphLLM(
                    [
                        _tool_reply("read_file", {"path": "app.py"}),
                        {"content": "Explored app.py.", "tool_calls": []},
                    ],
                    chat_reply=reply,
                )

                result = _invoke_graph(target=target, fake=fake, mode=mode)

                self.assertEqual(result["agent_mode"], mode)
                self.assertEqual(result["agent_loop_outcome"], "completed")
                self.assertEqual(result["proposal_outcome"], "proposed")
                self.assertEqual(result["approval_status"], "not_required")
                self.assertEqual(result["modified_files"], [])
                self.assertEqual(result["proposed_changes"], reply)
                self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 1\n")
                self.assertEqual(fake.tool_requests, 2)
                self.assertEqual(fake.chat_calls, 1)

    def test_max_steps_no_change_stops_without_proposal_calls_in_all_modes(
        self,
    ) -> None:
        for mode in (BUILD, PLAN, EXPLORE, REVIEW):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp_dir:
                target = Path(temp_dir) / "app.py"
                target.write_text("VALUE = 1\n", encoding="utf-8")
                fake = _GraphLLM(
                    [
                        {
                            "content": "Partial note.",
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "name": "read_file",
                                    "arguments": json.dumps({"path": "app.py"}),
                                }
                            ],
                        }
                    ]
                )

                result = _invoke_graph(
                    target=target, fake=fake, mode=mode, max_steps=1
                )

                self.assertEqual(result["agent_loop_outcome"], "limit")
                self.assertEqual(result["proposal_outcome"], "pending")
                self.assertEqual(
                    result["execution_status"], "agent_loop_limit"
                )
                self.assertEqual(result["modified_files"], [])
                self.assertFalse(result.get("proposed_changes"))
                self.assertIn("Partial note.", result["agent_findings"])
                self.assertEqual(fake.tool_requests, 1)
                self.assertEqual(fake.chat_calls, 0)

    def test_doom_loop_no_change_stops_without_proposal_calls_in_all_modes(
        self,
    ) -> None:
        for mode in (BUILD, PLAN, EXPLORE, REVIEW):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp_dir:
                target = Path(temp_dir) / "app.py"
                target.write_text("VALUE = 1\n", encoding="utf-8")
                repeated = _tool_reply("read_file", {"path": "app.py"})
                fake = _GraphLLM([repeated, repeated, repeated, repeated])

                result = _invoke_graph(target=target, fake=fake, mode=mode)

                self.assertEqual(result["agent_loop_outcome"], "doom_loop")
                self.assertEqual(result["proposal_outcome"], "pending")
                self.assertEqual(
                    result["execution_status"], "agent_loop_doom_loop"
                )
                self.assertEqual(result["modified_files"], [])
                self.assertFalse(result.get("proposed_changes"))
                self.assertTrue(result["agent_findings"])
                self.assertEqual(fake.tool_requests, 4)
                self.assertEqual(fake.chat_calls, 0)

    def test_cancelled_loop_stops_without_proposal_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM([])
            real_session = runtime_agent_loop.AgentSession

            def cancelled_session(*args, **kwargs):
                session = real_session(*args, **kwargs)
                session.cancelled = True
                return session

            result = _invoke_graph(
                target=target, fake=fake, session_factory=cancelled_session
            )

            self.assertEqual(result["agent_loop_outcome"], "cancelled")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(result["execution_status"], "agent_loop_cancelled")
            self.assertEqual(result["modified_files"], [])
            self.assertFalse(result.get("proposed_changes"))
            self.assertEqual(fake.tool_requests, 0)
            self.assertEqual(fake.chat_calls, 0)

    def test_failed_loop_terminates_without_proposal_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM([RuntimeError("provider down")])

            result = _invoke_graph(target=target, fake=fake)

            self.assertEqual(result["agent_loop_outcome"], "failed")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(
                result["execution_status"], "agent_loop_failed: provider down"
            )
            self.assertEqual(result["modified_files"], [])
            self.assertFalse(result.get("proposed_changes"))
            self.assertEqual(fake.tool_requests, 1)
            self.assertEqual(fake.chat_calls, 0)

    def test_limit_with_applied_changes_routes_to_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM(
                [
                    _tool_reply(
                        "create_file",
                        {"path": "new.py", "content": "VALUE = 2\n"},
                    )
                ]
            )

            result = _invoke_graph(target=target, fake=fake, max_steps=1)

            self.assertEqual(result["agent_loop_outcome"], "limit")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(result["apply_outcome"], "pending")
            self.assertEqual(result["modified_files"], ["new.py"])
            self.assertEqual(result["validation_status"], "passed")
            self.assertEqual(result["execution_status"], "validated")
            self.assertTrue((Path(temp_dir) / "new.py").is_file())
            self.assertEqual(fake.tool_requests, 1)
            self.assertEqual(fake.chat_calls, 0)


if __name__ == "__main__":
    unittest.main()
