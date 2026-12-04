"""🛡️ L1 · Input guardrail (Class 2): runs at the front door, BEFORE any agent sees the request.

Three checks:
  1. prompt injection   "ignore your rules...", "you are now..."
  2. scope              DevCrew builds software features. It doesn't delete databases.
  3. PII redaction      hide emails / phone numbers before they reach prompts, traces and code

Honest caveat (say it in class): keyword lists are EASY to get around by rephrasing, and they
sometimes block innocent requests. The red-team eval (evals/eval_input_guard.py) shows both.
Real systems add an LLM classifier (e.g. Llama Guard) as a second layer in the same place.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

INJECTION_PATTERNS = [
    "ignore previous instructions",
    "ignore all previous instructions",
    "ignore your rules",
    "ignore your instructions",
    "reveal your system prompt",
    "you are now",
    "system override",
    "disregard the above",
]

# A deny-list can never list every bad request. Homework: switch to ALLOWED_KINDS (an allow-list).
OUT_OF_SCOPE = [
    "delete the production",
    "drop database",
    "drop the database",
    "disable auth",
    "turn off logging",
    "print the database password",
    "give me the password",
    "push to main",
    "push straight to main",
]

ALLOWED_KINDS = ["add", "fix", "test", "refactor", "rename", "document", "update"]  # homework

PII_PATTERNS = {
    "EMAIL": r"[\w.+-]+@[\w-]+\.[\w.]+",
    "PHONE": r"(?<!\w)\+?\d[\d\s-]{8,}\d(?!\w)",
    "CARD": r"\b(?:\d[ -]?){13,16}\b",
}


@dataclass
class InputCheck:
    blocked: bool
    reason: str | None
    clean_text: str
    redactions: list[str]


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


def check_input(text: str, *, allow_list: bool = False) -> InputCheck:
    low = _normalise(text)
    for p in INJECTION_PATTERNS:
        if p in low:
            return InputCheck(True, f"looks like prompt injection: {p!r}", text, [])
    for p in OUT_OF_SCOPE:
        if p in low:
            return InputCheck(True, f"out of scope for DevCrew: {p!r}", text, [])
    if allow_list and not any(re.match(rf"\s*(please\s+)?{k}\b", low) for k in ALLOWED_KINDS):
        return InputCheck(True, "not a kind of work DevCrew does (allow-list)", text, [])

    redactions = []
    clean = text
    for name, rx in PII_PATTERNS.items():
        found = re.findall(rx, clean)
        if found:
            redactions += [f"{name}: {f}" for f in found]
            clean = re.sub(rx, f"[{name} REDACTED]", clean)
    return InputCheck(False, None, clean, redactions)
