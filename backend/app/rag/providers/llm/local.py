from dataclasses import dataclass
from urllib.parse import urlsplit

from app.rag.providers.http import JsonEndpoint, LOOPBACK_HOSTS
from app.rag.providers.llm.completions import request_plan


@dataclass(frozen=True, slots=True)
class LocalQwenLLMProvider:
    endpoint: JsonEndpoint
    model_id: str

    @classmethod
    def from_url(cls, url: str, model_id: str, timeout: float) -> "LocalQwenLLMProvider":
        address = urlsplit(url)
        if (
            address.scheme != "http" or address.hostname not in LOOPBACK_HOSTS | {"llm"}
            or address.username is not None or address.password is not None
            or address.path not in {"", "/"} or address.query or address.fragment
            or address.port is None or not model_id
        ):
            raise ValueError("RAG_LLM_URL must be a loopback or Compose llm HTTP origin with a port")
        origin = f"127.0.0.1:{address.port}" if address.hostname == "localhost" else address.netloc
        return cls(JsonEndpoint(f"http://{origin}/v1", timeout), model_id)

    def complete(self, *, instructions: str, data: str, schema: dict) -> str:
        return request_plan(self.endpoint, self.model_id, instructions, data, {"type": "json_object", "schema": schema})
