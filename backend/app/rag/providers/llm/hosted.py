from dataclasses import dataclass, replace
from typing import Literal

from app.rag.providers.http import JsonEndpoint
from app.rag.providers.llm.completions import plan_content, request_completion, request_plan
from app.rag.providers.llm.interface import ToolCall


@dataclass(frozen=True, slots=True)
class HostedLLMProvider:
    endpoint: JsonEndpoint
    model_id: str
    response_format: Literal["json_object", "json_schema"] = "json_object"
    reasoning_effort: str = "low"
    max_completion_tokens: int = 256

    def _format(self, schema: dict) -> dict:
        response_format: dict = {"type": self.response_format}
        if self.response_format == "json_schema":
            response_format["json_schema"] = {"name": "answer_plan", "strict": True, "schema": schema}
        return response_format

    def _token_options(self) -> dict:
        return {
            "reasoning_effort": self.reasoning_effort,
            "max_completion_tokens": self.max_completion_tokens,
        }

    def complete(self, *, instructions: str, data: str, schema: dict) -> str:
        return request_plan(
            self.endpoint, self.model_id, instructions, data, self._format(schema),
            token_options=self._token_options(),
        )

    def tool_turn(
        self, messages: list[dict], *, tools: list[dict] | None, schema: dict, timeout: float,
    ) -> ToolCall | str:
        options = self._token_options()
        if tools is None:
            options["response_format"] = self._format(schema)
        else:
            options.update(tools=tools, tool_choice="auto", parallel_tool_calls=False)
        endpoint = replace(self.endpoint, timeout=min(timeout, self.endpoint.timeout))
        choice = request_completion(endpoint, self.model_id, messages, options)
        if not isinstance(choice, dict) or not isinstance(message := choice.get("message"), dict):
            raise ValueError("Invalid assistant message")
        if message.get("role", "assistant") != "assistant":
            raise ValueError("Unexpected assistant message role")
        calls = message.get("tool_calls")
        if tools is not None and choice.get("finish_reason") == "tool_calls":
            if not isinstance(calls, list) or len(calls) != 1:
                raise ValueError("Expected one assistant tool call")
            return ToolCall.model_validate(calls[0])
        if calls is not None and calls != []:
            raise ValueError("Unexpected tool calls in assistant answer")
        return plan_content(choice)
