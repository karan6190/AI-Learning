from app.templates import render_reset_email


def test_email_contains_link():
    assert "https://example.com/reset?t=abc" in render_reset_email("https://example.com/reset?t=abc")


def test_email_mentions_expiry():
    assert "30 minutes" in render_reset_email("https://x"), "the email must say the link expires in 30 minutes"
