import asyncio
import os
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from time import sleep
from uuid import uuid4

import httpx
import pytest
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.assistant import rate_limit, router as assistant_router
from app.assistant.schemas import NoEvidence
from app.db import get_db
from app.main import app


CHAT = "/api/v1/assistant/chat"
RESULT = {
    "status": "insufficient_evidence",
    "answer": "Test reply",
    "applied_filters": [],
    "score_filters": None,
    "exact_scores": None,
    "sources": [],
}


@pytest.fixture
def service_calls(monkeypatch):
    calls = []

    def respond(db, request, loader, generation_loader):
        calls.append(request.message)
        return NoEvidence(status="insufficient_evidence", answer="Test reply", applied_filters=[])

    monkeypatch.setattr(assistant_router, "respond", respond)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)
    return calls


@pytest.fixture
def limiter_settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("RAG_ASSISTANT_RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("RAG_ASSISTANT_RATE_LIMIT_WINDOW_SECONDS", "60")
    monkeypatch.setenv("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_REQUESTS", "10")
    monkeypatch.setenv("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_WINDOW_SECONDS", "60")


@pytest.fixture
def redis_store(monkeypatch, limiter_settings):
    url = os.getenv("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL for Redis integration tests")
    monkeypatch.setenv("REDIS_URL", url)
    prefix = f"tadimetre:{{test-{uuid4().hex}}}"
    monkeypatch.setattr(rate_limit, "REDIS_KEY_PREFIX", prefix)
    client = rate_limit.redis_client(url)
    try:
        yield client, prefix
    finally:
        keys = list(client.scan_iter(match=f"{prefix}:*"))
        if keys:
            client.delete(*keys)


def chat(peer="198.51.100.2", *, forwarded=None, trusted_proxy=None, path=CHAT):
    async def send():
        application = ProxyHeadersMiddleware(app, trusted_hosts=trusted_proxy) if trusted_proxy else app
        transport = httpx.ASGITransport(app=application, client=(peer, 12345))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            if path == "/health":
                return await client.get(path)
            headers = {"X-Forwarded-For": forwarded} if forwarded is not None else {}
            return await client.post(path, headers=headers, json={"message": "Test"})

    return asyncio.run(send())


def test_redis_limits_clients_and_preserves_response(redis_store, service_calls):
    first = chat()
    assert first.status_code == 200 and first.json() == RESULT
    # A separate pool has no process-local rate counters in common with the first pool.
    rate_limit.redis_client.cache_clear()
    assert chat().status_code == 200
    blocked = chat()
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(blocked.headers["Retry-After"]) <= 60
    assert blocked.headers["Cache-Control"] == "no-store"

    assert chat("198.51.100.3").json() == RESULT
    assert service_calls == ["Test", "Test", "Test"]


def test_redis_window_expires_without_blocked_requests_charging_global_quota(
    redis_store, service_calls, monkeypatch,
):
    monkeypatch.setenv("RAG_ASSISTANT_RATE_LIMIT_REQUESTS", "1")
    monkeypatch.setenv("RAG_ASSISTANT_RATE_LIMIT_WINDOW_SECONDS", "1")
    monkeypatch.setenv("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_REQUESTS", "2")
    assert chat().status_code == 200
    blocked = chat()
    assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "1"
    sleep(1.05)
    assert chat().status_code == 200
    assert chat("198.51.100.3").status_code == 429
    client, prefix = redis_store
    assert len(list(client.scan_iter(match=f"{prefix}:client:*"))) == 1
    assert len(service_calls) == 2


def test_redis_admits_only_the_configured_global_quota_under_concurrency(redis_store, service_calls, monkeypatch):
    monkeypatch.setenv("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_REQUESTS", "3")
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(lambda i: chat(f"198.51.100.{i}").status_code, range(1, 9)))
    assert statuses.count(200) == 3 and statuses.count(429) == 5
    assert len(service_calls) == 3


@pytest.mark.parametrize("url", ["redis://127.0.0.1:1/0", "invalid-secret-setting"])
def test_redis_unavailable_blocks_chat_but_health_stays_up(
    limiter_settings, service_calls, monkeypatch, caplog, url,
):
    monkeypatch.setenv("REDIS_URL", url)
    monkeypatch.setattr(rate_limit, "next_redis_warning", 0)
    blocked = chat()
    assert blocked.status_code == 503
    assert blocked.json()["error"]["code"] == "assistant_unavailable"
    assert int(blocked.headers["Retry-After"]) > 0
    assert chat(path="/health").status_code == 200
    assert service_calls == []
    assert "Assistant Redis rate limiter unavailable" in caplog.text
    assert url not in caplog.text


def test_untrusted_forwarded_header_does_not_change_client(limiter_settings, service_calls, monkeypatch):
    monkeypatch.setenv("RAG_ASSISTANT_RATE_LIMIT_REQUESTS", "1")
    monkeypatch.setattr(rate_limit, "client_requests", {})
    monkeypatch.setattr(rate_limit, "global_requests", deque())
    assert chat(forwarded="198.51.100.10", trusted_proxy="192.0.2.1").status_code == 200
    assert chat(forwarded="198.51.100.11", trusted_proxy="192.0.2.1").status_code == 429
    assert service_calls == ["Test"]


def test_trusted_proxy_and_malformed_forwarded_values(limiter_settings, service_calls, monkeypatch):
    monkeypatch.setenv("RAG_ASSISTANT_RATE_LIMIT_REQUESTS", "1")
    monkeypatch.setattr(rate_limit, "client_requests", {})
    monkeypatch.setattr(rate_limit, "global_requests", deque())
    options = {"peer": "192.0.2.1", "trusted_proxy": "192.0.2.1"}
    assert chat(forwarded="198.51.100.10", **options).status_code == 200
    assert chat(forwarded="198.51.100.11", **options).status_code == 200
    assert chat(forwarded="198.51.100.10", **options).status_code == 429
    assert chat(forwarded="unknown-a", **options).status_code == 200
    assert chat(forwarded="unknown-b", **options).status_code == 429
    assert len(service_calls) == 3


def test_redis_client_uses_bounded_timeouts_and_disables_mutating_retries():
    rate_limit.redis_client.cache_clear()
    client = rate_limit.redis_client("redis://127.0.0.1:6379/0")
    try:
        kwargs = client.connection_pool.connection_kwargs
        assert kwargs["socket_connect_timeout"] == rate_limit.REDIS_CONNECT_TIMEOUT_SECONDS == 1.5
        assert kwargs["socket_timeout"] == rate_limit.REDIS_SOCKET_TIMEOUT_SECONDS == 1.5
        assert kwargs["health_check_interval"] == rate_limit.REDIS_HEALTH_CHECK_INTERVAL == 30
        assert kwargs["retry"]._retries == 0
        assert not kwargs.get("retry_on_error")
    finally:
        rate_limit.redis_client.cache_clear()


def test_redis_lost_response_after_mutation_is_not_replayed_and_fails_closed(redis_store, service_calls, monkeypatch):
    from redis.exceptions import TimeoutError as RedisTimeoutError

    real_client, prefix = redis_store

    class LostResponseRedis:
        def __init__(self):
            self.calls = 0

        def eval(self, *args, **kwargs):
            self.calls += 1
            # Execute the real atomic Lua mutation on Redis, then simulate losing the response.
            real_client.eval(*args, **kwargs)
            raise RedisTimeoutError("response lost after write")

    proxy = LostResponseRedis()
    monkeypatch.setattr(rate_limit, "redis_client", lambda _url: proxy)
    monkeypatch.setattr(rate_limit, "next_redis_warning", 0)
    response = chat()
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"
    assert service_calls == []
    assert proxy.calls == 1
    assert int(real_client.get(f"{prefix}:global")) == 1


def test_redis_failure_never_falls_back_to_process_local_limiter(limiter_settings, service_calls, monkeypatch):
    from redis.exceptions import ConnectionError as RedisConnectionError

    class FailingRedis:
        def __init__(self):
            self.calls = 0

        def eval(self, *args, **kwargs):
            self.calls += 1
            raise RedisConnectionError("transient drop")

    failing = FailingRedis()
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setattr(rate_limit, "redis_client", lambda _url: failing)
    monkeypatch.setattr(rate_limit, "next_redis_warning", 0)
    response = chat()
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"
    assert service_calls == []
    assert failing.calls == 1


def test_rate_limit_rejects_already_exhausted_deadline(limiter_settings, service_calls, monkeypatch):
    from starlette.requests import Request

    class NeverCalledRedis:
        def eval(self, *args, **kwargs):
            raise AssertionError("Redis must not be called after deadline")

    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setattr(rate_limit, "redis_client", lambda _url: NeverCalledRedis())
    request = Request({"type": "http", "method": "POST", "path": CHAT, "headers": [], "client": ("198.51.100.9", 1234)})
    with pytest.raises(TimeoutError):
        rate_limit.enforce_rate_limit(request, deadline=10.0, clock=lambda: 10.5)
