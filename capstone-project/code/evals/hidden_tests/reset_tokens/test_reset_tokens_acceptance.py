from datetime import datetime, timedelta, timezone

from app import reset_tokens as rt

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def test_new_token_is_valid():
    t = rt.create_token("alice@example.com", now=NOW)
    assert rt.validate(t, now=NOW + timedelta(minutes=1)) == "alice@example.com"


def test_expired_token():
    t = rt.create_token("alice@example.com", now=NOW)
    assert rt.validate(t, now=NOW + timedelta(minutes=31)) is None, \
        "a token created 31 minutes ago must be invalid (30-minute expiry)"


def test_token_single_use():
    t = rt.create_token("alice@example.com", now=NOW)
    rt.consume(t)
    assert rt.validate(t, now=NOW) is None, "a used token must not work a second time"


def test_tokens_are_random_and_long():
    a, b = rt.create_token("a@example.com", now=NOW), rt.create_token("a@example.com", now=NOW)
    assert a != b and len(a) >= 32, "tokens must be long and unguessable (secrets.token_urlsafe)"
