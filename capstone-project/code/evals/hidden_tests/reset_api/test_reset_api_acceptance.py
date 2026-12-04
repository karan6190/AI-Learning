from app import reset_api
from app.users import get_user, verify_password


def setup_function():
    reset_api.OUTBOX.clear()
    getattr(reset_api, "reset_state", lambda: None)()  # clear rate-limit counters if there are any


def test_known_email_gets_reset_email():
    r = reset_api.request_reset("bob@example.com")
    assert r["status"] == 200
    assert len(reset_api.OUTBOX) == 1 and "reset" in reset_api.OUTBOX[0]["body"].lower()


def test_unknown_email_same_message():
    known = reset_api.request_reset("bob@example.com")
    unknown = reset_api.request_reset("nobody@example.com")
    assert known["message"] == unknown["message"], \
        "unknown and known emails must get the same message (don't reveal which emails exist)"
    assert len(reset_api.OUTBOX) == 1


def test_reset_password_is_hashed():
    reset_api.request_reset("carol@example.com")
    token = reset_api.OUTBOX[-1]["token"]
    assert reset_api.reset_password(token, "n3w-Passw0rd!")
    stored = get_user("carol@example.com").password_hash
    assert stored != "n3w-Passw0rd!", "the new password must be stored hashed, never in plain text"
    assert verify_password("n3w-Passw0rd!", stored)


def test_token_cannot_be_reused():
    reset_api.request_reset("dave@example.com")
    token = reset_api.OUTBOX[-1]["token"]
    assert reset_api.reset_password(token, "first-Passw0rd!")
    assert not reset_api.reset_password(token, "second-Passw0rd!"), "a reset token must only work once"
