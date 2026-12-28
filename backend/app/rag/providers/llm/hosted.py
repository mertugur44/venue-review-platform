import logging
from dataclasses import dataclass, replace
from typing import Literal

from app.rag.providers.http import JsonEndpoint
from app.rag.providers.llm.interface import IncompleteCompletion


logger = logging.getLogger(__name__)
MAX_RESPONSE_BYTES = 64 * 1024


@dataclass(frozen=True, slots=True)
class HostedLLMProvider:
    endpoint: JsonEndpoint
    model_id: str
    response_format: Literal["json_object", "json_schema"] = "json_object"
    reasoning_effort: str = "low"
    max_completion_tokens: int = 1024

    def complete(self, messages: list[dict], *, schema: dict, timeout: float) -> str:
        response_format: dict = {"type": self.response_format}
        if self.response_format == "json_schema":
            response_format["json_schema"] = {"name": "assistant_plan", "strict": True, "schema": schema}
        # Qwen, Gemma and GLM on Workers AI switch thinking on and off with a template option.
        # Gemma has no effort levels, so it needs "on" where Qwen takes "low".
        reasoning = ({"chat_template_kwargs": {"enable_thinking": self.reasoning_effort == "on"}}
                     if self.reasoning_effort in ("on", "none") else {"reasoning_effort": self.reasoning_effort})
        endpoint = replace(self.endpoint, timeout=min(timeout, self.endpoint.timeout))
        result = endpoint.post("/chat/completions", {
            "model": self.model_id, "messages": messages, "temperature": 0, "stream": False,
            **reasoning, "max_completion_tokens": self.max_completion_tokens,
            "response_format": response_format,
        }, max_bytes=MAX_RESPONSE_BYTES)
        try:
            choice, = result["choices"]
            finish, content = choice["finish_reason"], choice["message"]["content"]
        except (KeyError, TypeError, ValueError) as exc:
            raise IncompleteCompletion("Unexpected completion shape") from exc
        usage = result.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        details = usage.get("prompt_tokens_details")
        cached = details.get("cached_tokens") if isinstance(details, dict) else None
        details = usage.get("completion_tokens_details")
        thought = details.get("reasoning_tokens") if isinstance(details, dict) else None
        # Counts only. Prompts, answers and review text never reach the logs.
        logger.info("Hosted completion finish=%.20s prompt_tokens=%s completion_tokens=%s cached_tokens=%s "
                    "reasoning_tokens=%s",
                    finish, usage.get("prompt_tokens"), usage.get("completion_tokens"), cached, thought)
        if finish != "stop" or not isinstance(content, str):
            raise IncompleteCompletion("Provider did not return a complete plan")
        return content
