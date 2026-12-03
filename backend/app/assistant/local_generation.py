import json
from dataclasses import dataclass
from http.client import HTTPConnection
from urllib.parse import urlsplit


MAX_RESPONSE_BYTES = 32 * 1024


@dataclass(frozen=True, slots=True)
class LlamaCppProvider:
    host: str
    port: int
    model_id: str
    timeout: float

    @classmethod
    def from_url(cls, url: str, model_id: str, timeout: float) -> "LlamaCppProvider":
        address = urlsplit(url)
        if (
            address.scheme != "http" or address.hostname not in {"localhost", "127.0.0.1", "::1", "llm"}
            or address.username is not None or address.password is not None
            or address.path not in {"", "/"} or address.query or address.fragment
            or address.port is None or not model_id
        ):
            raise ValueError("RAG_LLM_URL must be a loopback or Compose llm HTTP origin with a port")
        host = "127.0.0.1" if address.hostname == "localhost" else address.hostname
        return cls(host, address.port, model_id, timeout)

    def complete(self, *, instructions: str, data: str, schema: dict) -> str:
        body = json.dumps({
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": data},
            ],
            "response_format": {"type": "json_object", "schema": schema},
            "temperature": 0,
            "max_tokens": 128,
            "stream": False,
        }, ensure_ascii=False).encode("utf-8")
        connection = HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            connection.request(
                "POST", "/v1/chat/completions", body=body, headers={"Content-Type": "application/json"},
            )
            with connection.getresponse() as response:
                if response.status != 200:
                    raise RuntimeError("Local generation request failed")
                payload = response.read(MAX_RESPONSE_BYTES + 1)
                if len(payload) > MAX_RESPONSE_BYTES:
                    raise ValueError("Local generation response exceeded the byte limit")
            result = json.loads(payload)
            choice, = result["choices"]
            message = choice["message"]
            content = message["content"]
            if choice["finish_reason"] != "stop" or message.get("tool_calls") or not isinstance(content, str):
                raise ValueError("Local generation did not return a complete answer plan")
            return content
        finally:
            connection.close()
