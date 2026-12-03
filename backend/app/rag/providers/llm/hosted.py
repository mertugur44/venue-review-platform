from dataclasses import dataclass
from typing import Literal

from app.rag.providers.http import JsonEndpoint
from app.rag.providers.llm.completions import request_plan


@dataclass(frozen=True, slots=True)
class HostedLLMProvider:
    endpoint: JsonEndpoint
    model_id: str
    response_format: Literal["json_object", "json_schema"] = "json_object"

    def complete(self, *, instructions: str, data: str, schema: dict) -> str:
        response_format: dict = {"type": self.response_format}
        if self.response_format == "json_schema":
            response_format["json_schema"] = {"name": "answer_plan", "strict": True, "schema": schema}
        return request_plan(self.endpoint, self.model_id, instructions, data, response_format)
