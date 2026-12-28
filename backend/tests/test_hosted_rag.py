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
from app.rag.providers.llm.interface import IncompleteCompletion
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
