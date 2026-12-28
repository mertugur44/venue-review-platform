def test_health_returns_ok(request_api):
    response = request_api("GET", "/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
