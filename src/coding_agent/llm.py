"""Groq LLM client wrapper for the coding agent."""

from __future__ import annotations

import sys
from typing import Any

from groq import Groq

from .config import GROQ_API_KEY, GROQ_MODEL
from .response_log import (
    append_response,
    append_stream_chunk,
    finish_streamed_response,
    start_streamed_response,
)


class LLMClient:
    """Thin wrapper around the Groq client for chat completions."""

    def __init__(self, api_key: str | None = None, model: str = GROQ_MODEL) -> None:
        if api_key is None:
            api_key = GROQ_API_KEY
        if not api_key:
            raise ValueError("GROQ_API_KEY is not configured. Set it in your .env file.")
        self._client = Groq(api_key=api_key)
        self.model = model

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        log_section: str = "LLM Response",
        stream: bool = True,
    ) -> str:
        """Send a chat completion request and return the assistant's reply text."""
        if not stream:
            response = self._client.chat.completions.create(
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
            stream_response = self._client.chat.completions.create(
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
                sys.stdout.write(chunk)
                sys.stdout.flush()
                append_stream_chunk(chunk)
        finally:
            finish_streamed_response()

        sys.stdout.write("\n")
        sys.stdout.flush()
        return "".join(chunks)

    def structured_chat(
        self,
        messages: list[dict[str, str]],
        response_format: type[Any],
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> Any:
        """Send a chat completion request with a structured response format."""
        response = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=response_format,
        )
        content = response.choices[0].message.content or ""
        append_response("Structured LLM Response", messages, content)
        return content
