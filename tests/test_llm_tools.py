"""Tests for native tool calling in the LLM client."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from coding_agent.llm import LLMClient
from coding_agent.tools.registry import REGISTRY


def _tool_call(
    call_id: str,
    name: str,
    arguments: str,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def _response(
    content: str = "",
    tool_calls: list[SimpleNamespace] | None = None,
    finish_reason: str = "stop",
) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=content,
                    tool_calls=tool_calls or [],
                ),
                finish_reason=finish_reason,
            )
        ]
    )


class _FakeCompletions:
    def __init__(self, response: SimpleNamespace) -> None:
        self.response = response
        self.kwargs: dict | None = None
        self.calls = 0

    def create(self, **kwargs):
        self.kwargs = kwargs
        self.calls += 1
        return self.response


class _FailingCompletions:
    def __init__(self, error: Exception) -> None:
        self.error = error
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        raise self.error


class _FakeGroq:
    def __init__(self, response: SimpleNamespace) -> None:
        self.completions = _FakeCompletions(response)
        self.chat = SimpleNamespace(completions=self.completions)


class _StreamCompletions:
    def __init__(self, events: list[SimpleNamespace]) -> None:
        self.events = events
        self.kwargs: dict | None = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return iter(self.events)


def _stream_delta(reasoning: str | None = None, content: str | None = None):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(delta=SimpleNamespace(reasoning=reasoning, content=content))
        ]
    )


def _client(response: SimpleNamespace) -> tuple[LLMClient, _FakeGroq]:
    client = LLMClient(api_key="test-key", model="default-model")
    fake = _FakeGroq(response)
    client._client = fake
    return client, fake


class LLMToolCallingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._log_patch = patch("coding_agent.llm.append_response")
        self.log_response = self._log_patch.start()
        self.addCleanup(self._log_patch.stop)

    def test_plain_assistant_response_is_preserved(self) -> None:
        client, fake = _client(_response("Hello there."))
        tools = REGISTRY.openai_tools(names=["read_file"])

        result = client.chat_with_tools(
            [{"role": "user", "content": "hello"}],
            tools,
            model="override-model",
            temperature=0.1,
            max_tokens=256,
        )

        self.assertEqual(result["content"], "Hello there.")
        self.assertEqual(result["tool_calls"], [])
        self.assertFalse(result["has_tool_calls"])
        self.assertEqual(result["finish_reason"], "stop")

        request = fake.completions.kwargs
        self.assertIsNotNone(request)
        self.assertEqual(request["model"], "override-model")
        self.assertEqual(request["messages"], [{"role": "user", "content": "hello"}])
        self.assertEqual(request["temperature"], 0.1)
        self.assertEqual(request["max_tokens"], 256)
        self.assertEqual(request["tools"], tools)
        self.assertEqual(request["tool_choice"], "auto")
        self.log_response.assert_called_once()

    def test_tool_call_extracts_id_name_and_validated_arguments(self) -> None:
        raw_arguments = '{"path": "app.py"}'
        client, _ = _client(
            _response(
                tool_calls=[_tool_call("call-1", "read_file", raw_arguments)],
                finish_reason="tool_calls",
            )
        )
        tools = REGISTRY.openai_tools(names=["read_file"])

        result = client.chat_with_tools(
            [{"role": "user", "content": "read app.py"}],
            tools,
            registry=REGISTRY,
        )

        self.assertTrue(result["has_tool_calls"])
        self.assertEqual(result["finish_reason"], "tool_calls")
        call = result["tool_calls"][0]
        self.assertEqual(call["id"], "call-1")
        self.assertEqual(call["name"], "read_file")
        self.assertEqual(call["arguments"], {"path": "app.py"})
        self.assertEqual(call["raw_arguments"], raw_arguments)
        self.assertIsNone(call["parse_error"])
        self.assertEqual(call["validation_errors"], [])
        self.assertTrue(call["valid"])
        self.assertIsNone(call["error_type"])

    def test_multiple_tool_calls_are_all_normalized_in_order(self) -> None:
        client, _ = _client(
            _response(
                tool_calls=[
                    _tool_call("call-1", "read_file", '{"path": "a.py"}'),
                    _tool_call("call-2", "read_file", '{"path": 42}'),
                ],
                finish_reason="tool_calls",
            )
        )
        tools = REGISTRY.openai_tools(names=["read_file"])

        result = client.chat_with_tools([], tools, registry=REGISTRY)

        self.assertTrue(result["has_tool_calls"])
        self.assertEqual(
            [call["id"] for call in result["tool_calls"]], ["call-1", "call-2"]
        )
        first, second = result["tool_calls"]
        self.assertTrue(first["valid"])
        self.assertEqual(first["arguments"], {"path": "a.py"})
        self.assertFalse(second["valid"])
        self.assertEqual(second["error_type"], "invalid_arguments")

    def test_provider_error_is_raised_after_the_client(self) -> None:
        client = LLMClient(api_key="test-key", model="default-model")
        completions = _FailingCompletions(RuntimeError("provider exploded"))
        client._client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

        with self.assertRaises(RuntimeError):
            client.chat_with_tools([{"role": "user", "content": "hi"}], [])

        self.assertEqual(completions.calls, 1)

    def test_malformed_json_arguments_are_reported_not_raised(self) -> None:
        client, _ = _client(
            _response(
                tool_calls=[_tool_call("call-1", "read_file", "{not json")],
                finish_reason="tool_calls",
            )
        )
        tools = REGISTRY.openai_tools(names=["read_file"])

        result = client.chat_with_tools([], tools, registry=REGISTRY)

        call = result["tool_calls"][0]
        self.assertEqual(call["arguments"], {})
        self.assertIn("Malformed JSON", call["parse_error"])
        self.assertFalse(call["valid"])
        self.assertEqual(call["error_type"], "malformed_arguments")

    def test_non_object_json_arguments_are_reported(self) -> None:
        client, _ = _client(
            _response(
                tool_calls=[_tool_call("call-1", "read_file", '["app.py"]')],
                finish_reason="tool_calls",
            )
        )
        tools = REGISTRY.openai_tools(names=["read_file"])

        result = client.chat_with_tools([], tools, registry=REGISTRY)

        call = result["tool_calls"][0]
        self.assertIn("JSON object", call["parse_error"])
        self.assertFalse(call["valid"])

    def test_schema_invalid_arguments_are_reported(self) -> None:
        client, _ = _client(
            _response(
                tool_calls=[_tool_call("call-1", "read_file", '{"path": 42}')],
                finish_reason="tool_calls",
            )
        )
        tools = REGISTRY.openai_tools(names=["read_file"])

        result = client.chat_with_tools([], tools, registry=REGISTRY)

        call = result["tool_calls"][0]
        self.assertFalse(call["valid"])
        self.assertEqual(call["error_type"], "invalid_arguments")
        self.assertTrue(call["validation_errors"])
        self.assertIn("must be of type string", call["validation_errors"][0])

    def test_tool_not_offered_to_the_model_is_rejected(self) -> None:
        client, _ = _client(
            _response(
                tool_calls=[_tool_call("call-1", "delete_path", '{"path": "x"}')],
                finish_reason="tool_calls",
            )
        )
        tools = REGISTRY.openai_tools(names=["read_file"])

        result = client.chat_with_tools([], tools, registry=REGISTRY)

        call = result["tool_calls"][0]
        self.assertFalse(call["valid"])
        self.assertEqual(call["error_type"], "unknown_tool")
        self.assertEqual(call["validation_errors"], ["Unknown tool: delete_path"])

    def test_tool_call_without_a_name_is_reported(self) -> None:
        client, _ = _client(
            _response(
                tool_calls=[_tool_call("call-1", "", "{}")],
                finish_reason="tool_calls",
            )
        )
        tools = REGISTRY.openai_tools(names=["read_file"])

        result = client.chat_with_tools([], tools, registry=REGISTRY)

        call = result["tool_calls"][0]
        self.assertFalse(call["valid"])
        self.assertEqual(call["error_type"], "invalid_tool_call")
        self.assertIn("missing a function name", call["validation_errors"][0])

    def test_no_tools_omits_tool_parameters_from_the_request(self) -> None:
        client, fake = _client(_response("No tools needed."))

        result = client.chat_with_tools([{"role": "user", "content": "hi"}], [])

        self.assertEqual(result["content"], "No tools needed.")
        request = fake.completions.kwargs
        self.assertNotIn("tools", request)
        self.assertNotIn("tool_choice", request)

    def test_standalone_client_validates_against_offered_schema(self) -> None:
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "echo",
                    "description": "Echo text.",
                    "parameters": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}},
                        "required": ["text"],
                        "additionalProperties": False,
                    },
                },
            }
        ]
        client, _ = _client(
            _response(
                tool_calls=[_tool_call("call-1", "echo", '{"text": "hi"}')],
                finish_reason="tool_calls",
            )
        )

        result = client.chat_with_tools([], tools)

        call = result["tool_calls"][0]
        self.assertTrue(call["valid"])
        self.assertEqual(call["arguments"], {"text": "hi"})

    def test_malformed_tool_definitions_raise_before_the_request(self) -> None:
        client, fake = _client(_response("unused"))

        with self.assertRaises(ValueError):
            client.chat_with_tools([], [{"type": "function"}])

        self.assertEqual(fake.completions.calls, 0)

    def test_default_model_is_used_when_no_override_is_given(self) -> None:
        client, fake = _client(_response("ok"))
        tools = REGISTRY.openai_tools(names=["read_file"])

        client.chat_with_tools([], tools)

        self.assertEqual(fake.completions.kwargs["model"], "default-model")


class LLMStreamingTests(unittest.TestCase):
    def test_stream_chat_forwards_reasoning_and_content(self) -> None:
        events = [
            _stream_delta(reasoning="Check the parser. "),
            _stream_delta(content="Hel"),
            _stream_delta(content="lo"),
        ]
        client = LLMClient(api_key="test-key", model="m")
        client._client = SimpleNamespace(
            chat=SimpleNamespace(completions=_StreamCompletions(events))
        )
        reasoning: list[str] = []
        content: list[str] = []
        with (
            patch("coding_agent.llm.start_streamed_response"),
            patch("coding_agent.llm.append_stream_chunk"),
            patch("coding_agent.llm.finish_streamed_response"),
            patch("coding_agent.llm.append_reasoning") as log_reasoning,
        ):
            result = client.stream_chat(
                [{"role": "user", "content": "hi"}],
                on_reasoning=reasoning.append,
                on_content=content.append,
                log_section="Test",
            )

        self.assertEqual(result, "Hello")
        self.assertEqual(reasoning, ["Check the parser. "])
        self.assertEqual(content, ["Hel", "lo"])
        log_reasoning.assert_called_once_with("Test", "Check the parser. ")


if __name__ == "__main__":
    unittest.main()
