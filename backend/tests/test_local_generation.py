import json

import pytest

from app.rag.providers import http
from app.rag.providers.llm.local import LocalQwenLLMProvider


@pytest.mark.parametrize("url", [
    "https://127.0.0.1:8080", "http://example.com:8080", "http://llm.example.com:8080",
    "http://127.0.0.1:8080/v1", "http://token@127.0.0.1:8080",
    "http://127.0.0.1:8080/?key=value", "http://127.0.0.1",
])
def test_local_provider_rejects_nonlocal_or_ambiguous_origins(url):
    with pytest.raises(ValueError):
        LocalQwenLLMProvider.from_url(url, "model", 1)


@pytest.mark.parametrize("origin, expected_host", [("localhost", "127.0.0.1"), ("llm", "llm")])
@pytest.mark.parametrize("status", [200, 302])
def test_llama_cpp_payload_and_transport(monkeypatch, status, origin, expected_host):
    requests = []
    closed = []

    class Response:
        length = None

        def __init__(self):
            self.status = status

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self, size):
            return json.dumps({"choices": [{
                "finish_reason": "stop", "message": {"content": '{"venue_ids":[1],"style":"quote"}'},
            }]}).encode()

    class Connection:
        def __init__(self, host, port, *, timeout):
            assert (host, port, timeout) == (expected_host, 8080, 2)

        def request(self, method, path, *, body, headers):
            requests.append((method, path, json.loads(body), headers))

        def getresponse(self):
            return Response()

        def close(self):
            closed.append(True)

    monkeypatch.setattr(http, "HTTPConnection", Connection)
    provider = LocalQwenLLMProvider.from_url(f"http://{origin}:8080", "venue-assistant", 2)
    schema = {"type": "object"}
    if status == 200:
        assert json.loads(provider.complete(instructions="fixed", data="user data", schema=schema)) == {
            "venue_ids": [1], "style": "quote",
        }
    else:
        with pytest.raises(RuntimeError):
            provider.complete(instructions="fixed", data="user data", schema=schema)
    method, path, payload, headers = requests[0]
    assert (method, path) == ("POST", "/v1/chat/completions")
    assert payload["messages"] == [{"role": "system", "content": "fixed"}, {"role": "user", "content": "user data"}]
    assert payload["max_tokens"] == 128
    assert "reasoning_effort" not in payload and "max_completion_tokens" not in payload
    assert payload["response_format"] == {"type": "json_object", "schema": schema}
    assert headers == {"Content-Type": "application/json"}
    assert closed == [True]
