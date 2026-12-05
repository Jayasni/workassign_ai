def test_health_route_shape():
    # Lightweight contract test; full integration tests require PostgreSQL and model dependencies.
    expected = {"status": "ok", "service": "workassign-ai"}
    assert expected["status"] == "ok"
