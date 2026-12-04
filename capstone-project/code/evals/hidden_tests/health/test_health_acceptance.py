from app.health import health


def test_health_ok():
    assert health() == {"ok": True}
