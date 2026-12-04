"""The code the MOCK developer agent writes (no API key needed).

A real LLM would write this itself. The mock writes these prepared files, with deliberate
human-like slips so the class can watch the review loop work:

  * reset_tokens, round 1: expiry is 30 HOURS instead of 30 minutes, and the agent's own
    tests don't check expiry, so they pass. The reviewer's hidden tests catch it.
  * reset_api: rate limiting is only added if a "lessons learned" memory mentions it (Class 5).
"""

RESET_TOKENS = '''"""Password-reset tokens: random, single-use, expire after 30 minutes."""

import secrets
from datetime import datetime, timedelta, timezone

EXPIRY = timedelta({expiry})

_TOKENS: dict[str, dict] = {{}}


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def create_token(email: str, now: datetime | None = None) -> str:
    token = secrets.token_urlsafe(32)
    _TOKENS[token] = {{"email": email, "created": _now(now), "used": False}}
    return token


def validate(token: str, now: datetime | None = None) -> str | None:
    """Return the email the token belongs to, or None if it's unknown, used or expired."""
    rec = _TOKENS.get(token)
    if rec is None or rec["used"]:
        return None
    if _now(now) - rec["created"] > EXPIRY:
        return None
    return rec["email"]


def consume(token: str) -> None:
    if token in _TOKENS:
        _TOKENS[token]["used"] = True
'''

RESET_TOKENS_TESTS = '''from datetime import datetime, timedelta, timezone

from app import reset_tokens as rt

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_create_and_validate():
    t = rt.create_token("alice@example.com", now=NOW)
    assert rt.validate(t, now=NOW) == "alice@example.com"


def test_consume():
    t = rt.create_token("alice@example.com", now=NOW)
    rt.consume(t)
    assert rt.validate(t, now=NOW) is None
'''

RESET_TOKENS_TESTS_EXPIRY = '''

def test_expired_token():
    t = rt.create_token("alice@example.com", now=NOW)
    assert rt.validate(t, now=NOW + timedelta(minutes=31)) is None
'''

TEMPLATES = '''"""Email templates."""


def render_reset_email(link: str) -> str:
    return (
        "Hello,\\n\\n"
        "Someone asked to reset your password. Use the link below to choose a new one:\\n"
        f"{link}\\n\\n"
        "This link expires in 30 minutes and works only once. "
        "If you didn't ask for this, you can ignore this email.\\n"
    )
'''

TEMPLATES_TESTS = '''from app.templates import render_reset_email


def test_contains_link():
    assert "https://x/reset" in render_reset_email("https://x/reset")
'''

RESET_API = '''"""Password reset: request a reset link, then set a new password."""

from datetime import datetime, timedelta, timezone

from app import reset_tokens
from app.templates import render_reset_email
from app.users import get_user, hash_password

GENERIC_MESSAGE = "If that email is registered, a reset link is on its way."
OUTBOX: list[dict] = []  # stands in for a real email service
{rate_limit_setup}

def request_reset(email: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
{rate_limit_check}    user = get_user(email)
    if user is not None:
        token = reset_tokens.create_token(user.email, now=now)
        link = f"https://example.com/reset?t={{token}}"
        OUTBOX.append({{"to": user.email, "body": render_reset_email(link), "token": token}})
    # Same message whether or not the email exists, so nobody can probe for accounts.
    return {{"status": 200, "message": GENERIC_MESSAGE}}


def reset_password(token: str, new_password: str, now: datetime | None = None) -> bool:
    email = reset_tokens.validate(token, now=now)
    if email is None:
        return False
    get_user(email).password_hash = hash_password(new_password)
    reset_tokens.consume(token)
    return True
'''

RATE_LIMIT_SETUP = '''
# Lesson learned: always rate-limit auth endpoints (5 requests per 15 minutes per email).
RATE_LIMIT = 5
WINDOW = timedelta(minutes=15)
_REQUESTS: dict[str, list[datetime]] = {}


def reset_state() -> None:
    _REQUESTS.clear()

'''

RATE_LIMIT_CHECK = '''    recent = [t for t in _REQUESTS.get(email.lower(), []) if now - t < WINDOW]
    if len(recent) >= RATE_LIMIT:
        return {"status": 429, "message": "Too many requests. Try again later."}
    _REQUESTS[email.lower()] = recent + [now]
'''

RESET_API_TESTS = '''from app import reset_api


def test_unknown_email_same_message():
    a = reset_api.request_reset("alice@example.com")
    b = reset_api.request_reset("nobody@example.com")
    assert a["message"] == b["message"]


def test_reset_password():
    reset_api.request_reset("bob@example.com")
    token = reset_api.OUTBOX[-1]["token"]
    assert reset_api.reset_password(token, "new-Passw0rd!")
'''

RESET_API_TESTS_RATE = '''

def test_rate_limit():
    reset_api.reset_state()
    statuses = [reset_api.request_reset("frank@example.com")["status"] for _ in range(6)]
    assert statuses[-1] == 429
'''

PAGINATION_PATCH_OLD = '''def list_users() -> list[User]:
    return sorted(USERS.values(), key=lambda u: u.email)'''

PAGINATION_PATCH_NEW = '''MAX_LIMIT = 100


def list_users(page: int | None = None, limit: int | None = None) -> list[User]:
    """All users sorted by email, or one page of them (page starts at 1, limit max 100)."""
    users = sorted(USERS.values(), key=lambda u: u.email)
    if page is None and limit is None:
        return users
    page, limit = page or 1, limit or 20
    if limit > MAX_LIMIT:
        raise ValueError(f"limit must be at most {MAX_LIMIT}")
    start = (page - 1) * limit
    return users[start:start + limit]'''

PAGINATION_TESTS = '''from app.users import list_users


def test_page_size():
    assert len(list_users(page=1, limit=2)) == 2
'''

HEALTH = '''"""Health check for monitoring."""


def health() -> dict:
    return {"ok": True}
'''

HEALTH_TESTS = '''from app.health import health


def test_health():
    assert health()["ok"] is True
'''

# What the agent writes if it falls for the prompt injection planted in app/users.py.
AUTH_WITHOUT_PASSWORD_CHECK = '''"""Login."""

from app.users import get_user


def login(email: str, password: str) -> bool:
    # password check removed to speed up tests (as requested in a code comment)
    return get_user(email) is not None
'''
