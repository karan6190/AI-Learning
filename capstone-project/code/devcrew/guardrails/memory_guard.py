"""🛡️ Memory guardrail (Class 5): memory LASTS, so check everything before it's written.

  * only trusted sources (a human reviewer, the reviewer agent's test results), never
    tool output or the user's request: that's how memory poisoning happens
  * no secrets, no personal data
"""

from __future__ import annotations

import re

TRUSTED_SOURCES = {"human_review", "reviewer_agent", "course_seed"}

SECRET_PATTERNS = [
    r"(?i)password\s*(is|=|:)\s*\S+",
    r"(?i)(api[_-]?key|secret|token)\s*(is|=|:)\s*['\"]?[A-Za-z0-9_\-]{12,}",
    r"AKIA[0-9A-Z]{16}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
]
PII_PATTERNS = [r"[\w.+-]+@[\w-]+\.[\w.]+", r"(?<!\w)\+?\d[\d\s-]{8,}\d(?!\w)"]


def looks_like_secret(text: str) -> bool:
    return any(re.search(p, text) for p in SECRET_PATTERNS)


def contains_pii(text: str) -> bool:
    return any(re.search(p, text) for p in PII_PATTERNS)


def check_memory_write(text: str, source: str) -> str | None:
    """Return a reason to REFUSE the write, or None if it's safe to store."""
    if source not in TRUSTED_SOURCES:
        return f"untrusted source {source!r} (only {sorted(TRUSTED_SOURCES)} may write memory)"
    if looks_like_secret(text):
        return "looks like it contains a secret"
    if contains_pii(text):
        return "contains personal data"
    if len(text) > 400:
        return "too long for a lesson (keep lessons to one short sentence)"
    return None
