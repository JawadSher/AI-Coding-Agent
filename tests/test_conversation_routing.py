"""Intent routing tests: conversational messages skip project analysis."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from coding_agent.graph import nodes
from coding_agent.graph.edges import route_after_agent_loop, route_after_user_input
from coding_agent.intent import (
    CONVERSATION,
    PROJECT,
    classify_request_intent,
    is_conversational_request,
)
from coding_agent.state import AgentState


class _ChatLLM:
    """Minimal stand-in for LLMClient.chat used by the direct-response node."""

    def __init__(self, reply: str | Exception) -> None:
        self.reply = reply
        self.calls: list[tuple[list[dict], dict]] = []

    def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class IntentClassificationTests(unittest.TestCase):
    def test_casual_messages_route_to_conversation(self) -> None:
        cases = [
            "Hi",
            "Hello!",
            "hey there",
            "Good morning",
            "Hi, how are you?",
            "Hi how are you doing today?",
            "How's it going?",
            "what's up",
            "I'm good, thanks. How about you?",
            "thanks!",
            "Thank you so much",
            "ok",
            "cool, thanks",
            "who are you?",
            "what can you do?",
            "Introduce yourself",
            "bye",
            "good night",
            "tell me a joke",
            "what is the capital of France",
            "how are you? also what can you do?",
        ]
        for message in cases:
            with self.subTest(message=message):
                self.assertTrue(is_conversational_request(message))
                self.assertEqual(classify_request_intent(message), CONVERSATION)

    def test_project_requests_still_route_to_project_workflow(self) -> None:
        cases = [
            "Hi, fix app.py",
            "Hi, how are you? check my project",
            "analyze my project",
            "Check my project",
            "Fix the login bug",
            "Explain how authentication works",
            "Review src/auth.py",
            "Run the tests",
            "@app.py explain this",
            "Traceback (most recent call last): ValueError",
            "what is wrong",
            "why does it fail",
            "Hi, can you check my project?",
            "",
        ]
        for message in cases:
            with self.subTest(message=message):
                self.assertFalse(is_conversational_request(message))
                self.assertEqual(classify_request_intent(message), PROJECT)

    def test_curly_apostrophes_are_normalized(self) -> None:
        self.assertTrue(is_conversational_request("How\u2019s it going?"))


class IntentRoutingTests(unittest.TestCase):
    def test_route_after_user_input(self) -> None:
        self.assertEqual(
            route_after_user_input(
                AgentState(execution_status="exited", request_intent=PROJECT)
            ),
            "final_report",
        )
        self.assertEqual(
            route_after_user_input(
                AgentState(execution_status="running", request_intent=CONVERSATION)
            ),
            "direct_response",
        )
        self.assertEqual(
            route_after_user_input(
                AgentState(execution_status="running", request_intent=PROJECT)
            ),
            "analyze_request",
        )

    def test_route_after_agent_loop_keeps_completed_answers_direct(self) -> None:
        completed_answer = AgentState(
            agent_mode="build",
            execution_status="agent_loop_complete",
            agent_findings="The project is a small calculator.",
            approval_status="not_required",
        )
        self.assertEqual(route_after_agent_loop(completed_answer), "final_report")

        changed = AgentState(
            agent_mode="build",
            execution_status="agent_loop_complete",
            agent_findings="Updated app.py.",
            modified_files=["app.py"],
            approval_status="approved",
        )
        self.assertEqual(route_after_agent_loop(changed), "validate_changes")

        stopped = AgentState(
            agent_mode="build",
            execution_status="agent_loop_limit",
            agent_findings="Partial findings.",
        )
        self.assertEqual(route_after_agent_loop(stopped), "propose_solution")


class UserInputRoutingTests(unittest.TestCase):
    def test_conversational_input_skips_approval_prompt(self) -> None:
        state = AgentState()
        with (
            patch.object(nodes, "prompt_input", return_value="Hi how are you?") as ask,
            patch.object(nodes, "reset_response_log"),
            patch.object(nodes, "reset_events"),
            patch.object(nodes, "emit_event") as emit,
        ):
            result = nodes.user_input(state)

        self.assertEqual(ask.call_count, 1)
        self.assertEqual(result.request_intent, CONVERSATION)
        self.assertEqual(result.approval_status, "not_required")
        self.assertEqual(result.execution_status, "running")
        event_types = [call.args[0] for call in emit.call_args_list]
        self.assertIn("request_intent", event_types)
        approval = next(
            call
            for call in emit.call_args_list
            if call.args[0] == "approval_result" and call.kwargs.get("stage") == "run"
        )
        self.assertEqual(approval.kwargs.get("scope"), "not_required")
        self.assertTrue(approval.kwargs.get("approved"))

    def test_project_input_keeps_run_approval_prompt(self) -> None:
        with (
            patch.object(
                nodes, "prompt_input", side_effect=["fix app.py", "yes"]
            ) as ask,
            patch.object(nodes, "reset_response_log"),
            patch.object(nodes, "reset_events"),
            patch.object(nodes, "emit_event"),
        ):
            result = nodes.user_input(AgentState())

        self.assertEqual(ask.call_count, 2)
        self.assertEqual(result.request_intent, PROJECT)
        self.assertEqual(result.approval_status, "approved")


class DirectResponseNodeTests(unittest.TestCase):
    def test_direct_response_calls_llm_without_project_context_or_tools(self) -> None:
        fake = _ChatLLM("I'm doing well, thanks for asking! How can I help?")
        state = AgentState(user_request="Hi how are you?")
        with (
            patch.object(nodes, "LLMClient", return_value=fake),
            patch.object(nodes, "emit_event"),
            redirect_stdout(io.StringIO()),
        ):
            result = nodes.direct_response(state)

        self.assertEqual(
            result.direct_response,
            "I'm doing well, thanks for asking! How can I help?",
        )
        self.assertEqual(result.execution_status, "direct_response_complete")
        self.assertIsNone(result.project_directory)
        self.assertEqual(result.dependency_info, {})
        self.assertEqual(result.inspected_files, [])
        self.assertEqual(result.retrieved_code, [])
        self.assertEqual(result.agent_steps, 0)
        self.assertEqual(len(fake.calls), 1)
        messages, kwargs = fake.calls[0]
        self.assertEqual([message["role"] for message in messages], ["system", "user"])
        self.assertEqual(messages[1]["content"], "Hi how are you?")
        self.assertEqual(kwargs.get("log_section"), "Direct Response")
        self.assertNotIn("tools", kwargs)

    def test_direct_response_reports_provider_failure(self) -> None:
        fake = _ChatLLM(RuntimeError("provider unavailable"))
        state = AgentState(user_request="Hi")
        with (
            patch.object(nodes, "LLMClient", return_value=fake),
            patch.object(nodes, "emit_event"),
        ):
            result = nodes.direct_response(state)

        self.assertEqual(result.direct_response, "")
        self.assertEqual(
            result.execution_status, "direct_response_failed: provider unavailable"
        )


class FinalReportConversationTests(unittest.TestCase):
    def test_conversation_report_renders_only_the_reply(self) -> None:
        state = AgentState(
            user_request="Hi how are you?",
            request_intent=CONVERSATION,
            direct_response="I'm doing well, thanks! How are you?",
            execution_status="direct_response_complete",
        )
        output = io.StringIO()
        with (
            patch.object(nodes, "emit_event") as emit,
            redirect_stdout(output),
        ):
            result = nodes.final_report(state)

        rendered = output.getvalue()
        self.assertIn("I'm doing well, thanks! How are you?", rendered)
        self.assertNotIn("Tests executed", rendered)
        self.assertNotIn("Task summary", rendered)
        emit.assert_called_once()
        self.assertEqual(emit.call_args.kwargs.get("request_intent"), CONVERSATION)
        self.assertTrue(emit.call_args.kwargs.get("completed"))
        self.assertEqual(result.request_intent, CONVERSATION)

    def test_conversation_failure_renders_error_instead_of_reply(self) -> None:
        state = AgentState(
            user_request="Hi",
            request_intent=CONVERSATION,
            direct_response="",
            execution_status="direct_response_failed: provider unavailable",
        )
        output = io.StringIO()
        with (
            patch.object(nodes, "emit_event"),
            redirect_stdout(output),
        ):
            nodes.final_report(state)

        rendered = output.getvalue()
        self.assertIn("provider unavailable", rendered)

    def test_build_report_shows_agent_findings_when_no_changes_were_made(self) -> None:
        state = AgentState(
            user_request="Analyze my project",
            agent_mode="build",
            agent_findings="The project is a small calculator app.",
            execution_status="agent_loop_complete",
        )
        output = io.StringIO()
        with (
            patch.object(nodes, "emit_event"),
            redirect_stdout(output),
        ):
            nodes.final_report(state)

        self.assertIn("The project is a small calculator app.", output.getvalue())


class ConversationGraphIntegrationTests(unittest.TestCase):
    def test_full_graph_greeting_skips_project_inspection_and_tools(self) -> None:
        from coding_agent.cli import create_initial_state
        from coding_agent.graph.builder import graph

        fake = _ChatLLM("I'm doing great, thanks! How can I help?")
        output = io.StringIO()
        with (
            patch.object(nodes, "prompt_input", return_value="Hi how are you?") as ask,
            patch.object(nodes, "LLMClient", return_value=fake),
            patch.object(nodes, "reset_response_log"),
            patch.object(nodes, "reset_events"),
            patch.object(nodes, "emit_event"),
            patch.object(
                nodes,
                "discover_project",
                side_effect=AssertionError("project discovery must not run"),
            ),
            patch.object(
                nodes,
                "retrieve_relevant_code",
                side_effect=AssertionError("code retrieval must not run"),
            ),
            patch.object(
                nodes,
                "run_agent_loop",
                side_effect=AssertionError("tool loop must not run"),
            ),
            redirect_stdout(output),
        ):
            result = graph.invoke(
                create_initial_state(),
                config={"configurable": {"thread_id": "test-conversation-greeting"}},
            )

        self.assertEqual(result["request_intent"], CONVERSATION)
        self.assertEqual(
            result["direct_response"], "I'm doing great, thanks! How can I help?"
        )
        self.assertEqual(result["execution_status"], "direct_response_complete")
        self.assertEqual(result["approval_status"], "not_required")
        self.assertIsNone(result["project_directory"])
        self.assertEqual(result["project_profile"], {})
        self.assertEqual(result["inspected_files"], [])
        self.assertEqual(result["retrieved_code"], [])
        self.assertEqual(result["agent_findings"], "")
        self.assertEqual(result["agent_steps"], 0)
        self.assertEqual(result["modified_files"], [])
        # One prompt for the message itself, no run-level approval question.
        self.assertEqual(ask.call_count, 1)
        # Exactly one lightweight LLM call for the reply.
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("I'm doing great, thanks! How can I help?", output.getvalue())


if __name__ == "__main__":
    unittest.main()
