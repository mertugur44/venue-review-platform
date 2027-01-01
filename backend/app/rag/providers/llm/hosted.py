import logging
import re
from dataclasses import dataclass, replace
from time import perf_counter
from typing import Literal

from app.rag.providers.http import JsonEndpoint
from app.rag.providers.llm.interface import IncompleteCompletion, TruncatedCompletion


logger = logging.getLogger(__name__)
MAX_RESPONSE_BYTES = 64 * 1024
ALLOWED_FINISH_REASONS = frozenset({"stop", "length", "content_filter", "tool_calls", "function_call"})


def _safe_token_count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _safe_char_count(value: object) -> int | None:
    return len(value) if isinstance(value, str) else None


def _reasoning_char_count(message: dict) -> int | None:
    for key in ("reasoning_content", "reasoning"):
        if key in message:
            count = _safe_char_count(message[key])
            if count is not None:
                return count
    return None


def _safe_finish_reason(value: object) -> str:
    return value if isinstance(value, str) and value in ALLOWED_FINISH_REASONS else "other"


def _safe_model_label(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._/@:-]", "_", value)[:60]


@dataclass(frozen=True, slots=True)
class HostedLLMProvider:
    endpoint: JsonEndpoint
    model_id: str
    response_format: Literal["json_object", "json_schema"] = "json_object"
    reasoning_effort: str = "low"
    max_completion_tokens: int = 1024

    @property
    def thinking_enabled(self) -> bool:
        return self.reasoning_effort != "none"

    def without_thinking(self) -> "HostedLLMProvider":
        return replace(self, reasoning_effort="none")

    def complete(self, messages: list[dict], *, schema: dict, timeout: float) -> str:
        response_format: dict = {"type": self.response_format}
        if self.response_format == "json_schema":
            response_format["json_schema"] = {"name": "assistant_plan", "strict": True, "schema": schema}
        # Qwen, Gemma and GLM on Workers AI switch thinking on and off with a template option.
        # Gemma has no effort levels, so it needs "on" where Qwen takes "low".
        reasoning = ({"chat_template_kwargs": {"enable_thinking": self.reasoning_effort == "on"}}
                     if self.reasoning_effort in ("on", "none") else {"reasoning_effort": self.reasoning_effort})
        endpoint = replace(self.endpoint, timeout=min(timeout, self.endpoint.timeout))
        model_label = _safe_model_label(self.model_id)
        started = perf_counter()
        result = endpoint.post("/chat/completions", {
            "model": self.model_id, "messages": messages, "temperature": 0, "stream": False,
            **reasoning, "max_completion_tokens": self.max_completion_tokens,
            "response_format": response_format,
        }, max_bytes=MAX_RESPONSE_BYTES)
        elapsed_ms = (perf_counter() - started) * 1000
        try:
            choice, = result["choices"]
            finish = choice["finish_reason"]
            message = choice["message"]
            if not isinstance(message, dict):
                raise TypeError("message must be a dict")
            content = message.get("content")
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("Hosted completion invalid_shape model=%s ms=%.1f", model_label, elapsed_ms)
            raise IncompleteCompletion("Unexpected completion shape") from exc
        usage = result.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        details = usage.get("prompt_tokens_details")
        cached = _safe_token_count(details.get("cached_tokens")) if isinstance(details, dict) else None
        details = usage.get("completion_tokens_details")
        thought = _safe_token_count(details.get("reasoning_tokens")) if isinstance(details, dict) else None
        content_chars = _safe_char_count(content)
        reasoning_chars = _reasoning_char_count(message)
        # Validated counts, allowlisted finish reasons, and latency only. Never log prompts or provider payloads.
        logger.info(
            "Hosted completion model=%s finish=%s ms=%.1f prompt_tokens=%s completion_tokens=%s "
            "cached_tokens=%s reasoning_tokens=%s content_chars=%s reasoning_chars=%s",
            model_label, _safe_finish_reason(finish), elapsed_ms,
            _safe_token_count(usage.get("prompt_tokens")),
            _safe_token_count(usage.get("completion_tokens")),
            cached, thought, content_chars, reasoning_chars,
        )
        if finish == "length":
            raise TruncatedCompletion("Provider reached max_completion_tokens before finishing the plan")
        if finish != "stop" or not isinstance(content, str):
            raise IncompleteCompletion("Provider did not return a complete plan")
        return content
