"""The LLM: a real model on Groq, or a MOCK that answers with simple rules.

Every agent "skill" in DevCrew calls ask(prompt, mock=...). The prompt is always built,
so you can print it and see exactly what a real model would get. If GROQ_API_KEY is set
(and MOCK_LLM isn't "true") the prompt goes to Groq. Otherwise mock() answers instead,
so every class runs offline and free.

STATS counts calls, tokens and an ILLUSTRATIVE cost, so we can compare approaches and
enforce budgets (Class 8). Small models are priced cheaper than standard ones, which is
why the complexity router (Class 4) saves money.
"""

from __future__ import annotations

import json
import os
import re
from typing import Callable

from devcrew import tracing

# Illustrative prices in $ per 1,000 tokens (NOT a real price list).
PRICE_PER_1K = {"small": 0.0002, "standard": 0.001}
MODELS = {
    "small": os.getenv("LLM_SMALL_MODEL", "llama-3.1-8b-instant"),
    "standard": os.getenv("LLM_MODEL", "openai/gpt-oss-20b"),
}

STATS = {"calls": 0, "tokens": 0, "cost": 0.0}
_CLIENTS: dict = {}
_ANNOUNCED = False


def reset_stats() -> None:
    STATS.update(calls=0, tokens=0, cost=0.0)


def is_mock() -> bool:
    return os.getenv("MOCK_LLM", "").lower() == "true" or not os.getenv("GROQ_API_KEY")


def announce() -> None:
    global _ANNOUNCED
    if not _ANNOUNCED:
        _ANNOUNCED = True
        if is_mock():
            print("  (Mock LLM: no API key needed. Put GROQ_API_KEY in code/.env to use a real model.)")
        else:
            print(f"  (Real LLM on Groq: {MODELS['standard']}, small model: {MODELS['small']})")


def _client(size: str):
    if size not in _CLIENTS:
        from langchain_groq import ChatGroq

        _CLIENTS[size] = ChatGroq(model=MODELS[size], temperature=0.2)
    return _CLIENTS[size]


def ask(prompt: str, mock: Callable[[], str], *, purpose: str = "llm", size: str = "standard") -> str:
    """Send one prompt to the LLM (or the mock). Counts tokens and cost, and records a span."""
    announce()
    model = f"mock-{size}" if is_mock() else MODELS[size]
    with tracing.span(f"llm:{purpose}", model=model) as sp:
        if is_mock():
            reply = mock()
        else:
            from langchain_core.messages import HumanMessage

            reply = _client(size).invoke([HumanMessage(prompt)]).content.strip()
        tokens = (len(prompt) + len(reply)) // 4  # about 4 characters per token
        cost = tokens / 1000 * PRICE_PER_1K[size]
        STATS["calls"] += 1
        STATS["tokens"] += tokens
        STATS["cost"] += cost
        sp["tokens"] = tokens
        sp["cost"] = round(cost, 5)
    return reply


def parse_json(reply: str):
    """LLMs often wrap JSON in ```json fences or add a sentence. Grab the outermost {...} or [...]."""
    for pattern in (r"\{.*\}", r"\[.*\]"):
        m = re.search(pattern, reply, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                continue
    return None


def ask_json(prompt: str, mock: Callable[[], object], **kw):
    """Like ask(), but the mock returns a Python object and the reply is parsed as JSON."""
    reply = ask(prompt + "\n\nReturn ONLY valid JSON, no commentary.", mock=lambda: json.dumps(mock()), **kw)
    return parse_json(reply)
