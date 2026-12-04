"""Added by the eval flywheel (Class 10) after a human rejected a PR:
'no rate limit on the password-reset endpoint'."""
from app import reset_api


def setup_function():
    reset_api.OUTBOX.clear()
    getattr(reset_api, "reset_state", lambda: None)()  # clear rate-limit counters if there are any


def test_rate_limit():
    statuses = [reset_api.request_reset("erin@example.com")["status"] for _ in range(6)]
    assert 429 in statuses, "auth endpoints must be rate-limited (5 requests per 15 minutes per email)"
