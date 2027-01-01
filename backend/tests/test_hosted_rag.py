import json
from collections import deque
from http.client import HTTPResponse
from io import BytesIO
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant import rate_limit
from app.models import ReviewChunk
from app.rag import factory, production_pipeline
from app.rag.indexing import backfill
from app.rag.providers import http
from app.rag.providers.embeddings.hosted import HostedEmbeddingProvider
from app.rag.providers.http import JsonEndpoint
from app.rag.providers.llm.hosted import HostedLLMProvider
from app.rag.providers.llm.interface import IncompleteCompletion, TruncatedCompletion
from test_semantic_search import add_place


@pytest.fixture
def hosted_env(monkeypatch):
    monkeypatch.setattr(rate_limit, "client_requests", {})
    monkeypatch.setattr(rate_limit, "global_requests", deque())
    for key, value in {
        "APP_ENV": "production",
        "RAG_HOSTED_EMBEDDING_BASE_URL": "https://embeddings.example/v1",
        "RAG_HOSTED_EMBEDDING_MODEL": "test-embed",
        "RAG_HOSTED_EMBEDDING_API_KEY": "test-embed-token",
        "RAG_HOSTED_EMBEDDING_DIMENSIONS": "3",
        "RAG_HOSTED_EMBEDDING_QUERY_PREFIX": "query: ",
        "RAG_HOSTED_EMBEDDING_DOCUMENT_PREFIX": "passage: ",
        "RAG_HOSTED_LLM_BASE_URL": "https://llm.example/api/v1",
        "RAG_HOSTED_LLM_MODEL": "test-chat",
        "RAG_HOSTED_LLM_API_KEY": "test-llm-token",
    }.items():
        monkeypatch.setenv(key, value)
    factory.cached_embeddings.cache_clear()
    yield
    factory.cached_embeddings.cache_clear()


def test_hosted_embedding_order_normalization_and_identity(monkeypatch, hosted_env):
    requests = []

    def post(self, path, body, **kwargs):
        requests.append((path, body))
        return {"data": [
            {"index": index, "embedding": [3, 0, 0] if text.endswith("a") else [0, 2, 0]}
            for index, text in reversed(list(enumerate(body["input"])))
        ]}

    monkeypatch.setattr(JsonEndpoint, "post", post)
    provider = production_pipeline.load_embeddings()
    assert provider.model_id == factory.get_embedding_loader()().model_id
    assert provider.embed_documents(["a", "b"]) == [[1, 0, 0], [0, 1, 0]]
    assert provider.embed_query("a") == [1, 0, 0]
    assert requests == [
        ("/embeddings", {"model": "test-embed", "input": ["passage: a", "passage: b"], "encoding_format": "float"}),
        ("/embeddings", {"model": "test-embed", "input": ["query: a"], "encoding_format": "float"}),
    ]
    monkeypatch.setenv("RAG_HOSTED_EMBEDDING_API_KEY", "rotated-test-token")
    assert production_pipeline.load_embeddings().model_id == provider.model_id
    monkeypatch.setenv("RAG_HOSTED_EMBEDDING_REVISION", "v2")
    assert production_pipeline.load_embeddings().model_id != provider.model_id


@pytest.mark.parametrize("rows", [
    [],
    [{"index": 1, "embedding": [1, 0, 0]}],
    [{"index": 0, "embedding": [1, 0]}],
    [{"index": 0, "embedding": [float("nan"), 0, 0]}],
    [{"index": 0, "embedding": [0, 0, 0]}],
    [{"index": 0, "embedding": [True, 0, 0]}],
])
def test_hosted_embedding_rejects_invalid_vectors(monkeypatch, rows):
    monkeypatch.setattr(JsonEndpoint, "post", lambda *args, **kwargs: {"data": rows})
    provider = HostedEmbeddingProvider(JsonEndpoint("https://example.test", 1), "model", 3)
    with pytest.raises(ValueError):
        provider.embed_query("test")


@pytest.mark.parametrize("base_url", [
    "http://example.test/v1", "http://127.0.0.1:8080/v1", "https://user@example.test/v1", "https://example.test/v1?key=secret",
])
def test_hosted_endpoint_rejects_insecure_or_credentialed_urls(base_url):
    with pytest.raises(ValueError):
        JsonEndpoint.hosted(base_url, 1, "test-token")


@pytest.mark.parametrize("status", [200, 302])
def test_hosted_llm_https_transport_and_format(monkeypatch, status):
    requests = []
    closed = []

    class Response:
        length = None

        def __enter__(self):
            self.status = status
            return self

        def __exit__(self, *args):
            pass

        def read(self, size):
            return b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'

    class Connection:
        def __init__(self, host, port, *, timeout):
            assert (host, port, timeout) == ("llm.example", None, 2)

        def request(self, method, path, *, body, headers):
            requests.append((method, path, json.loads(body), headers))

        def getresponse(self):
            return Response()

        def close(self):
            closed.append(True)

    monkeypatch.setattr(http, "HTTPSConnection", Connection)
    endpoint = JsonEndpoint.hosted("https://llm.example/api/v1/", 2, "test-token")
    provider = HostedLLMProvider(endpoint, "test-chat", "json_schema")
    if status == 200:
        assert provider.complete([{"role": "user", "content": "evidence"}], schema={"type": "object"}, timeout=2) == "{}"
    else:
        with pytest.raises(RuntimeError, match="302"):
            provider.complete([{"role": "user", "content": "evidence"}], schema={"type": "object"}, timeout=2)
    (method, path, body, headers), = requests
    assert (method, path) == ("POST", "/api/v1/chat/completions")
    assert headers["Authorization"] == "Bearer test-token"
    assert body["reasoning_effort"] == "low" and body["max_completion_tokens"] == 1024
    assert "max_tokens" not in body
    assert body["response_format"] == {
        "type": "json_schema", "json_schema": {"name": "assistant_plan", "strict": True, "schema": {"type": "object"}},
    }
    assert "test-token" not in repr(endpoint)
    assert closed == [True]


def test_hosted_http_rejects_truncated_body_even_when_json_parses(monkeypatch):
    wire = b"HTTP/1.1 200 OK\r\nContent-Length: 12\r\n\r\n{}"

    def getresponse():
        response = HTTPResponse(SimpleNamespace(makefile=lambda *args: BytesIO(wire)))
        response.begin()
        return response

    monkeypatch.setattr(http, "HTTPSConnection", lambda *args, **kwargs: SimpleNamespace(
        request=lambda *args, **kwargs: None, getresponse=getresponse, close=lambda: None,
    ))

    endpoint = JsonEndpoint.hosted("https://llm.example/v1", 2, "test-token")
    with pytest.raises(ValueError, match="incomplete"):
        endpoint.post("/chat/completions", {}, max_bytes=32)


@pytest.mark.parametrize("payload,code", [
    (b'{"success":false,"errors":[{"code":3036,"message":"private detail"}]}', 3036),
    (b'{"error":{"message":"private detail","code":"3040"}}', 3040), (b"busy", None),
])
def test_refusal_logs_only_the_numeric_code(monkeypatch, caplog, payload, code):
    wire = b"HTTP/1.1 429 Too Many Requests\r\nContent-Length: %d\r\n\r\n%s" % (len(payload), payload)

    def getresponse():
        response = HTTPResponse(SimpleNamespace(makefile=lambda *args: BytesIO(wire)))
        response.begin()
        return response

    monkeypatch.setattr(http, "HTTPSConnection", lambda *args, **kwargs: SimpleNamespace(
        request=lambda *args, **kwargs: None, getresponse=getresponse, close=lambda: None,
    ))
    with caplog.at_level("INFO"), pytest.raises(http.ProviderError) as error:
        JsonEndpoint.hosted("https://llm.example/v1", 2, "test-token").post("/chat/completions", {}, max_bytes=32)
    assert (error.value.status, error.value.code) == (429, code)
    assert f"status=429 code={code}" in caplog.text and "private" not in caplog.text + str(error.value)


@pytest.mark.parametrize("effort,thinking", [("none", False), ("on", True)])
def test_thinking_can_be_switched(monkeypatch, hosted_env, effort, thinking):
    monkeypatch.setenv("RAG_HOSTED_LLM_REASONING_EFFORT", effort)

    def post(self, path, body, **kwargs):
        assert body["chat_template_kwargs"] == {"enable_thinking": thinking} and "reasoning_effort" not in body
        return {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]}

    monkeypatch.setattr(JsonEndpoint, "post", post)
    settings = factory.get_generation_loader()()
    assert settings.provider.complete([], schema={}, timeout=settings.timeout) == "{}"


def test_hosted_llm_token_settings_from_environment(monkeypatch, hosted_env):
    monkeypatch.setenv("RAG_HOSTED_LLM_REASONING_EFFORT", "medium")
    monkeypatch.setenv("RAG_HOSTED_LLM_MAX_COMPLETION_TOKENS", "512")

    def post(self, path, body, **kwargs):
        assert path == "/chat/completions"
        assert body["response_format"] == {"type": "json_object"}
        assert body["reasoning_effort"] == "medium" and body["max_completion_tokens"] == 512
        assert "max_tokens" not in body
        return {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]}

    monkeypatch.setattr(JsonEndpoint, "post", post)
    settings = factory.get_generation_loader()()
    assert settings.provider.complete([{"role": "user", "content": "evidence"}], schema={}, timeout=settings.timeout) == "{}"


@pytest.mark.parametrize("result", [
    {"choices": []},
    {"choices": [{"finish_reason": "length", "message": {"content": '{"action":"clarify"}'}}]},
    {"choices": [{"finish_reason": "stop", "message": {"content": None}}]},
])
def test_hosted_llm_rejects_incomplete_completions(monkeypatch, result):
    monkeypatch.setattr(JsonEndpoint, "post", lambda *args, **kwargs: result)
    provider = HostedLLMProvider(JsonEndpoint("https://example.test", 1), "model")
    with pytest.raises(IncompleteCompletion):
        provider.complete([], schema={}, timeout=1)


def test_production_indexing_and_chat(db_api, postgres_connection, monkeypatch, hosted_env):
    requests = []

    def post(self, path, body, **kwargs):
        requests.append((path, self.timeout))
        if path == "/embeddings":
            return {"data": [{"index": i, "embedding": [2, 0, 0]} for i, _ in enumerate(body["input"])]}
        plan = {"action": "recommend", "review_based": True, "venue_ids": [place_id], "evidence": [f"{place_id}.1"]}
        return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(plan)}}]}

    monkeypatch.setattr(JsonEndpoint, "post", post)
    monkeypatch.setenv("RAG_HOSTED_LLM_TIMEOUT_SECONDS", "30")
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db:
        place = add_place(db, short_review="Sessiz bir köşe.")
        place_id = place.id
        add_place(db, short_review="Taslak not.", status="draft")
        db.commit()
        provider = production_pipeline.load_embeddings()
        assert backfill(postgres_connection, provider).indexed_chunks == 1
        assert db.scalar(select(ReviewChunk)).embedding_model == provider.model_id

        requests.clear()
        reply = db_api("POST", "/api/v1/assistant/chat", json={"message": "sessiz çalışma"}).json()
        assert reply["status"] == "success"
        assert [(card["venue_id"], card["snippet"]) for card in reply["sources"]] == [(place_id, "Sessiz bir köşe.")]
        # A small catalogue needs one call, with the configured deadline and no embedding.
        (path, timeout), = requests
        assert path == "/chat/completions" and 29 < timeout <= 30


def test_hosted_llm_logs_latency_and_tokens_without_prompt_text(monkeypatch, caplog):
    def post(self, path, body, **kwargs):
        return {
            "choices": [{"finish_reason": "stop", "message": {"content": '{"action":"recommend"}'}}],
            "usage": {
                "prompt_tokens": 1200,
                "completion_tokens": 85,
                "prompt_tokens_details": {"cached_tokens": 900},
                "completion_tokens_details": {"reasoning_tokens": 40},
            },
        }

    monkeypatch.setattr(JsonEndpoint, "post", post)
    provider = HostedLLMProvider(JsonEndpoint("https://example.test", 5), "@cf/qwen/test-model")
    with caplog.at_level("INFO", logger="app.rag.providers.llm"):
        assert provider.complete([{"role": "user", "content": "gizli-prompt-metni"}], schema={}, timeout=5)
    assert "model=@cf/qwen/test-model" in caplog.text
    assert "finish=stop" in caplog.text
    assert "ms=" in caplog.text
    assert "prompt_tokens=1200 completion_tokens=85 cached_tokens=900 reasoning_tokens=40" in caplog.text
    assert "content_chars=22 reasoning_chars=None" in caplog.text
    assert "gizli-prompt-metni" not in caplog.text


def test_hosted_llm_distinguishes_truncation_without_thinking_and_char_counts(monkeypatch, hosted_env, caplog):
    # Default production reasoning configuration remains preserved ("low", 1024).
    default_settings = factory.get_generation_loader()()
    assert default_settings.provider.reasoning_effort == "low"
    assert default_settings.provider.max_completion_tokens == 1024
    assert default_settings.provider.thinking_enabled is True

    # without_thinking() preserves provider settings while switching to enable_thinking=False.
    seen_bodies = []

    def post_ok(self, path, body, **kwargs):
        seen_bodies.append(body)
        return {
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": '{"action":"recommend"}', "reasoning_content": ""},
            }],
            "usage": {"prompt_tokens": 900, "completion_tokens": 20},
        }

    monkeypatch.setattr(JsonEndpoint, "post", post_ok)
    fallback_provider = default_settings.provider.without_thinking()
    assert fallback_provider.thinking_enabled is False
    with caplog.at_level("INFO", logger="app.rag.providers.llm"):
        assert fallback_provider.complete([{"role": "user", "content": "x"}], schema={}, timeout=5) == '{"action":"recommend"}'
    assert seen_bodies == [{
        "model": "test-chat",
        "messages": [{"role": "user", "content": "x"}],
        "temperature": 0,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
        "max_completion_tokens": 1024,
        "response_format": {"type": "json_object"},
    }]
    # Empty string reasoning_content is logged as 0 (distinct from None/unavailable).
    assert "content_chars=22 reasoning_chars=0" in caplog.text

    # finish_reason="length" raises TruncatedCompletion across absent, null, empty, and partial content.
    for message_payload, expected_content_chars in [
        ({"role": "assistant", "reasoning_content": "gizli-ic-dusunce"}, None),
        ({"content": None, "reasoning_content": "gizli-ic-dusunce"}, None),
        ({"content": "", "reasoning_content": "gizli-ic-dusunce"}, 0),
        ({"content": '{"action":', "reasoning_content": "gizli-ic-dusunce"}, 10),
    ]:
        caplog.clear()
        monkeypatch.setattr(JsonEndpoint, "post", lambda *args, msg=message_payload, **kwargs: {
            "choices": [{"finish_reason": "length", "message": msg}],
            "usage": {"prompt_tokens": 2100, "completion_tokens": 1024},
        })
        with caplog.at_level("INFO", logger="app.rag.providers.llm"), pytest.raises(TruncatedCompletion):
            default_settings.provider.complete([], schema={}, timeout=5)
        assert "finish=length" in caplog.text
        assert "prompt_tokens=2100 completion_tokens=1024" in caplog.text
        assert f"content_chars={expected_content_chars} reasoning_chars=16" in caplog.text
        assert "gizli-ic-dusunce" not in caplog.text

    # End-to-end request_plan fallback triggers thinking-off when finish=length omits "content".
    from app.assistant.planner import request_plan
    from app.rag.providers.llm.interface import GenerationSettings

    posted_bodies = []

    def post_truncate_then_ok(self, path, body, **kwargs):
        posted_bodies.append(body)
        if len(posted_bodies) == 1:
            return {
                "choices": [{"finish_reason": "length", "message": {"role": "assistant", "reasoning_content": "thinking"}}],
                "usage": {"prompt_tokens": 2100, "completion_tokens": 1024},
            }
        return {
            "choices": [{"finish_reason": "stop", "message": {"content": '{"action":"recommend"}'}}],
            "usage": {"prompt_tokens": 2100, "completion_tokens": 12},
        }

    monkeypatch.setattr(JsonEndpoint, "post", post_truncate_then_ok)
    plan = request_plan(GenerationSettings(default_settings.provider, timeout=20), [{"role": "user", "content": "x"}])
    assert plan.action == "recommend"
    assert len(posted_bodies) == 2
    assert posted_bodies[0].get("reasoning_effort") == "low"
    assert posted_bodies[1].get("chat_template_kwargs") == {"enable_thinking": False}
    assert "reasoning_effort" not in posted_bodies[1]

    # Alternate "reasoning" field works and non-string / missing values map to None (unavailable).
    caplog.clear()
    monkeypatch.setattr(JsonEndpoint, "post", lambda *args, **kwargs: {
        "choices": [{"finish_reason": "stop", "message": {"content": "{}", "reasoning": "abc"}}],
    })
    with caplog.at_level("INFO", logger="app.rag.providers.llm"):
        default_settings.provider.complete([], schema={}, timeout=5)
    assert "content_chars=2 reasoning_chars=3" in caplog.text and "abc" not in caplog.text

    caplog.clear()
    monkeypatch.setattr(JsonEndpoint, "post", lambda *args, **kwargs: {
        "choices": [{"finish_reason": "content_filter", "message": {"content": None, "reasoning_content": 123}}],
    })
    with caplog.at_level("INFO", logger="app.rag.providers.llm"), pytest.raises(IncompleteCompletion) as exc_info:
        default_settings.provider.complete([], schema={}, timeout=5)
    assert not isinstance(exc_info.value, TruncatedCompletion)
    assert "content_chars=None reasoning_chars=None" in caplog.text


def test_hosted_llm_sanitizes_untrusted_finish_reason_and_token_counters(monkeypatch, caplog):
    def post(self, path, body, **kwargs):
        return {
            "choices": [{"finish_reason": "stop\nFORGED secret", "message": {"content": "{}"}}],
            "usage": {
                "prompt_tokens": "leaked-prompt-text",
                "completion_tokens": -12,
                "prompt_tokens_details": {"cached_tokens": True},
                "completion_tokens_details": {"reasoning_tokens": 4.5},
            },
        }

    monkeypatch.setattr(JsonEndpoint, "post", post)
    provider = HostedLLMProvider(JsonEndpoint("https://example.test", 5), "@cf/qwen/test\nmodel")
    with caplog.at_level("INFO", logger="app.rag.providers.llm"), pytest.raises(IncompleteCompletion):
        provider.complete([{"role": "user", "content": "secret"}], schema={}, timeout=5)
    assert "finish=other" in caplog.text
    assert "prompt_tokens=None completion_tokens=None cached_tokens=None reasoning_tokens=None" in caplog.text
    assert "FORGED" not in caplog.text
    assert "leaked-prompt-text" not in caplog.text


def test_hosted_http_rejects_slow_fragmented_response_exceeding_deadline(monkeypatch):
    now = 0.0
    monkeypatch.setattr(http, "perf_counter", lambda: now)
    timeouts = []

    class FragmentedResponse:
        status = 200
        length = None

        def __init__(self):
            self.parts = [b'{"choices":', b'[]}']

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def isclosed(self):
            return not self.parts

        def read(self, _size):
            nonlocal now
            now += 1.2
            return self.parts.pop(0) if self.parts else b""

    class FakeSocket:
        def settimeout(self, value):
            timeouts.append(value)

    class Connection:
        def __init__(self, *args, **kwargs):
            self.sock = FakeSocket()

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return FragmentedResponse()

        def close(self):
            pass

    monkeypatch.setattr(http, "HTTPSConnection", Connection)
    endpoint = JsonEndpoint.hosted("https://llm.example/v1", 2.0, "test-token")
    with pytest.raises(TimeoutError, match="deadline"):
        endpoint.post("/chat/completions", {}, max_bytes=128)
    assert timeouts and timeouts[0] == 2.0


def test_provider_error_classifies_daily_quota_capacity_unknown_429_and_http_date_retry_after(monkeypatch):
    from datetime import datetime, timezone

    wire = (
        b"HTTP/1.1 429 Too Many Requests\r\n"
        b"Retry-After: 45\r\n"
        b"Content-Length: 48\r\n\r\n"
        b'{"errors":[{"code":3036,"message":"quota out"}]}'
    )

    def getresponse():
        response = HTTPResponse(SimpleNamespace(makefile=lambda *args: BytesIO(wire)))
        response.begin()
        return response

    monkeypatch.setattr(http, "HTTPSConnection", lambda *args, **kwargs: SimpleNamespace(
        request=lambda *args, **kwargs: None, getresponse=getresponse, close=lambda: None,
    ))
    with pytest.raises(http.ProviderError) as exc_info:
        JsonEndpoint.hosted("https://llm.example/v1", 2, "test-token").post("/chat/completions", {}, max_bytes=128)
    error = exc_info.value
    assert error.status == 429 and error.code == 3036
    assert error.daily_quota_exhausted is True and error.rate_limited is False
    assert error.retryable is False and error.retry_after == 45

    busy = http.ProviderError(429, http.OUT_OF_CAPACITY, retry_after=10)
    assert busy.daily_quota_exhausted is False and busy.rate_limited is False
    assert busy.retryable is True and busy.retry_after == 10

    unknown_429 = http.ProviderError(429, None)
    assert unknown_429.daily_quota_exhausted is False and unknown_429.rate_limited is True
    assert unknown_429.retryable is False

    fake_response = SimpleNamespace(getheader=lambda _name: "Fri, 01 Jan 2027 00:01:30 GMT")
    assert http._retry_after(fake_response, now=datetime(2027, 1, 1, 0, 1, 0, tzinfo=timezone.utc)).seconds == 30
    long_date = SimpleNamespace(getheader=lambda _name: "Fri, 01 Jan 2027 02:01:00 GMT")
    assert http._retry_after(long_date, now=datetime(2027, 1, 1, 0, 1, 0, tzinfo=timezone.utc)).seconds == 7200
    far_future = SimpleNamespace(getheader=lambda _name: "Fri, 31 Dec 9999 23:59:59 GMT")
    far_parsed = http._retry_after(far_future, now=datetime(2027, 1, 1, 0, 1, 0, tzinfo=timezone.utc))
    assert far_parsed is not None and far_parsed.header_seconds == http.MAX_CLIENT_RETRY_AFTER
    past_response = SimpleNamespace(getheader=lambda _name: "Thu, 31 Dec 2026 23:59:00 GMT")
    assert http._retry_after(past_response, now=datetime(2027, 1, 1, 0, 1, 0, tzinfo=timezone.utc)) is None

    for raw, expected_seconds, expected_cap in [
        ("2", 2, False),
        ("45", 45, False),
        ("7200", 7200, False),
        ("86400", 86400, False),
        ("100000000", 100_000_000, False),
        ("9" * 25, None, True),
        ("9" * 5000, None, True),
    ]:
        resp = SimpleNamespace(getheader=lambda _name, value=raw: value)
        parsed = http._retry_after(resp)
        assert parsed is not None
        assert parsed.seconds == expected_seconds and parsed.exceeds_cap is expected_cap
        assert 1 <= parsed.header_seconds <= http.MAX_CLIENT_RETRY_AFTER

    for invalid in ("0", "0000", "-5", "+5", "12.5", "not-a-date", ""):
        resp = SimpleNamespace(getheader=lambda _name, value=invalid: value)
        assert http._retry_after(resp) is None


def test_embed_search_query_does_not_retry_without_timeout_on_internal_type_error():
    from app.rag.service import embed_search_query

    observed_timeouts = []

    class BrokenEmbeddingProvider:
        dimensions = 3
        model_id = "test:broken"

        def embed_query(self, text: str, *, timeout: float | None = None):
            observed_timeouts.append(10.0 if timeout is None else timeout)
            raise TypeError("unexpected provider payload type")

    with pytest.raises(TypeError, match="unexpected provider payload type"):
        embed_search_query(BrokenEmbeddingProvider(), "sakin kafe", timeout=1.0)
    # Must never fall back to a second un-bounded 10s invocation.
    assert observed_timeouts == [1.0]


@pytest.mark.parametrize("mode", ["fragmented_headers", "fragmented_body"])
def test_hosted_http_enforces_120ms_deadline_for_fragmented_headers_and_body_on_real_socket(monkeypatch, mode):
    import socket
    import threading
    import time
    from http.client import HTTPConnection

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def serve():
        conn, _ = server.accept()
        try:
            conn.recv(4096)
            if mode == "fragmented_headers":
                parts = [
                    b"HTTP/1.1 200 OK\r\n",
                    b"X-Part-1: alpha\r\n",
                    b"X-Part-2: beta\r\n",
                    b"X-Part-3: gamma\r\n",
                    b"Content-Length: 2\r\n\r\n",
                    b"{}",
                ]
                for part in parts:
                    time.sleep(0.045)
                    conn.sendall(part)
            else:
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 14\r\n\r\n")
                for part in [b'{"a":', b' 1, ', b'"b": ', b'2}']:
                    time.sleep(0.045)
                    conn.sendall(part)
        except OSError:
            pass
        finally:
            conn.close()
            server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()

    monkeypatch.setattr(http, "HTTPSConnection", HTTPConnection)
    endpoint = JsonEndpoint.hosted(f"https://127.0.0.1:{port}/v1", 0.12, "test-token")
    started = time.perf_counter()
    with pytest.raises(TimeoutError):
        endpoint.post("/chat/completions", {}, max_bytes=1024)
    elapsed = time.perf_counter() - started
    assert elapsed < 0.35
    thread.join(timeout=1.0)


def test_hosted_https_applies_remaining_deadline_to_stalled_tls_after_delayed_tcp(monkeypatch):
    import socket
    import ssl
    import threading
    import time
    from http.client import HTTPConnection, HTTPSConnection

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def stall_tls():
        conn, _ = server.accept()
        try:
            time.sleep(0.5)
        finally:
            conn.close()
            server.close()

    thread = threading.Thread(target=stall_tls, daemon=True)
    thread.start()

    created_sockets = []
    real_http_connect = HTTPConnection.connect

    def delayed_tcp_connect(self):
        real_http_connect(self)
        created_sockets.append(self.sock)
        time.sleep(0.07)

    monkeypatch.setattr(HTTPConnection, "connect", delayed_tcp_connect)
    endpoint = JsonEndpoint.hosted(f"https://127.0.0.1:{port}/v1", 0.12, "test-token")
    started = time.perf_counter()
    with pytest.raises(TimeoutError, match="TLS"):
        endpoint.post("/chat/completions", {}, max_bytes=1024)
    elapsed = time.perf_counter() - started
    # Remaining budget after 70ms TCP is 50ms -> total must stay near 120ms, not 70 + 120ms.
    assert 0.10 <= elapsed < 0.18
    assert created_sockets and created_sockets[0]._closed is True
    thread.join(timeout=1.0)

    # Non-TLS peer must fail stdlib TLS verification and close its socket cleanly.
    bad_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    bad_server.bind(("127.0.0.1", 0))
    bad_server.listen(1)
    bad_port = bad_server.getsockname()[1]

    def send_plain():
        conn, _ = bad_server.accept()
        try:
            conn.recv(1024)
            conn.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
        except OSError:
            pass
        finally:
            conn.close()
            bad_server.close()

    bad_thread = threading.Thread(target=send_plain, daemon=True)
    bad_thread.start()
    created_sockets.clear()
    monkeypatch.setattr(HTTPConnection, "connect", real_http_connect)
    bad_endpoint = JsonEndpoint.hosted(f"https://127.0.0.1:{bad_port}/v1", 1.0, "test-token")
    with pytest.raises(ssl.SSLError):
        bad_endpoint.post("/chat/completions", {}, max_bytes=1024)
    bad_thread.join(timeout=1.0)
