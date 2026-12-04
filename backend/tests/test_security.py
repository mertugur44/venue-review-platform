from collections import deque

import app.assistant.router as assistant_router


CHAT = "/api/v1/assistant/chat"


def test_production_hardening_hides_docs_and_sets_headers(request_api, monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("RAG_MODE", "local")
    assert request_api("GET", "/openapi.json").status_code == 200

    monkeypatch.setenv("RAG_MODE", "production")
    for path in ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"):
        assert request_api("GET", path).status_code == 404

    response = request_api("GET", "/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert response.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"
    assert response.headers["content-security-policy"] == "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"


def test_production_assistant_rate_limit_returns_429(request_api, monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("RAG_MODE", "production")
    monkeypatch.setenv("RAG_ASSISTANT_RATE_LIMIT_REQUESTS", "1")
    monkeypatch.setenv("RAG_ASSISTANT_RATE_LIMIT_WINDOW_SECONDS", "60")
    monkeypatch.setenv("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_REQUESTS", "100")
    monkeypatch.setenv("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_WINDOW_SECONDS", "86400")
    with assistant_router.rate_lock:
        assistant_router.client_requests.clear()
        assistant_router.global_requests.clear()

    headers = {"Content-Type": "application/json", "X-Forwarded-For": "198.51.100.10"}
    first = request_api("POST", CHAT, headers=headers, content=b"{}")
    assert first.status_code == 422

    blocked = request_api("POST", CHAT, headers=headers, content=b"{}")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert int(blocked.headers["retry-after"]) > 0
    assert blocked.headers["cache-control"] == "no-store"


def test_global_rate_limit_does_not_track_rejected_new_clients(request_api, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_REQUESTS", "1")
    monkeypatch.setattr(assistant_router, "client_requests", {})
    monkeypatch.setattr(assistant_router, "global_requests", deque())

    accepted = request_api("POST", CHAT, json={}, headers={"X-Forwarded-For": "198.51.100.10"})
    assert accepted.status_code == 422
    rejected = request_api("POST", CHAT, json={}, headers={"X-Forwarded-For": "198.51.100.11"})
    assert rejected.status_code == 429
    assert set(assistant_router.client_requests) == {"198.51.100.10"}


def test_oversized_rate_limit_setting_uses_default(request_api, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RAG_ASSISTANT_RATE_LIMIT_REQUESTS", "9" * 5000)
    monkeypatch.setenv("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_REQUESTS", "100")
    monkeypatch.setattr(assistant_router, "client_requests", {})
    monkeypatch.setattr(assistant_router, "global_requests", deque())

    for _ in range(10):
        assert request_api("POST", CHAT, json={}).status_code == 422
    assert request_api("POST", CHAT, json={}).status_code == 429
