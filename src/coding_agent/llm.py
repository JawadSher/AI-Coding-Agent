"""Groq LLM client wrapper for the coding agent."""

from __future__ import annotations

import time
from typing import Any

from groq import Groq

from .config import GROQ_API_KEY, GROQ_MODEL, LLM_MAX_RETRIES, LLM_RETRY_BASE_DELAY
from .response_log import (
    append_response,
    append_stream_chunk,
    finish_streamed_response,
    start_streamed_response,
)


def _is_transient(exc: Exception) -> bool:
    """Return True for retryable provider failures (rate limit, 5xx, network)."""
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    if isinstance(status, int) and (status == 429 or status >= 500):
        return True
    message = str(exc).lower()
    return any(
        marker in message
        for marker in ("429", "rate_limit", "timeout", "connection", "temporarily")
    )


class LLMClient:
    """Thin wrapper around the Groq client for chat completions."""

    def __init__(self, api_key: str | None = None, model: str = GROQ_MODEL) -> None:
        if api_key is None:
            api_key = GROQ_API_KEY
        if not api_key:
            raise ValueError(
                "GROQ_API_KEY is not configured. Set it in your .env file."
            )
        self._client = Groq(api_key=api_key)
        self.model = model

    def _create_with_retry(self, **kwargs: Any) -> Any:
        """Call the completions API, retrying transient failures with backoff."""
        attempt = 0
        while True:
            try:
                return self._client.chat.completions.create(**kwargs)
            except Exception as exc:  # noqa: BLE001
                attempt += 1
                if attempt > LLM_MAX_RETRIES or not _is_transient(exc):
                    raise
                time.sleep(LLM_RETRY_BASE_DELAY * (2 ** (attempt - 1)))

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        log_section: str = "LLM Response",
        stream: bool = False,
    ) -> str:
        """Send a chat completion request and return the assistant's reply text."""
        if not stream:
            response = self._create_with_retry(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = response.choices[0].message.content or ""
            append_response(log_section, messages, content)
            return content

        start_streamed_response(log_section, messages)
        chunks: list[str] = []
        try:
            stream_response = self._create_with_retry(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            for event in stream_response:
                if not event.choices:
                    continue
                delta = event.choices[0].delta
                chunk = getattr(delta, "content", None)
                if not chunk:
                    continue
                chunks.append(chunk)
                append_stream_chunk(chunk)
        finally:
            finish_streamed_response()
        return "".join(chunks)

    def structured_chat(
        self,
        messages: list[dict[str, str]],
        response_format: type[Any],
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> Any:
        """Send a chat completion request with a structured response format."""
        response = self._create_with_retry(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=response_format,
        )
        content = response.choices[0].message.content or ""
        append_response("Structured LLM Response", messages, content)
        return content

    def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        log_section: str = "Agent Tool Loop",
    ) -> dict[str, Any]:
        """Send a chat request with native tool definitions.

        Returns {"content": str, "tool_calls": [{"id", "name", "arguments"}]}.
        """
        response = self._create_with_retry(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools,
            tool_choice="auto",
        )
        message = response.choices[0].message
        content = getattr(message, "content", None) or ""
        tool_calls: list[dict[str, Any]] = []
        for call in getattr(message, "tool_calls", None) or []:
            function = getattr(call, "function", None)
            tool_calls.append(
                {
                    "id": getattr(call, "id", "") or "",
                    "name": getattr(function, "name", "") or "",
                    "arguments": getattr(function, "arguments", "") or "{}",
                }
            )
        append_response(
            log_section,
            messages,
            content or f"(tool calls: {[call['name'] for call in tool_calls]})",
        )
        return {"content": content, "tool_calls": tool_calls}
