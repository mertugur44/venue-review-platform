from dataclasses import dataclass
from typing import Literal

from app.rag.providers.http import JsonEndpoint
from app.rag.providers.llm.completions import request_plan


@dataclass(frozen=True, slots=True)
class HostedLLMProvider:
    endpoint: JsonEndpoint
    model_id: str
    response_format: Literal["json_object", "json_schema"] = "json_object"
    reasoning_effort: str = "low"
    max_completion_tokens: int = 256

    def complete(self, *, instructions: str, data: str, schema: dict) -> str:
        response_format: dict = {"type": self.response_format}
        if self.response_format == "json_schema":
            response_format["json_schema"] = {"name": "answer_plan", "strict": True, "schema": schema}
        return request_plan(
            self.endpoint, self.model_id, instructions, data, response_format,
            token_options={
                "reasoning_effort": self.reasoning_effort,
                "max_completion_tokens": self.max_completion_tokens,
            },
        )
