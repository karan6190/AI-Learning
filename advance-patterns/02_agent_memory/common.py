"""
Shared helpers for the Agent Memory demos.

Everything here is deliberately small and readable, so you can open it in class.

  get_llm()           -> a real Groq LLM if GROQ_API_KEY is set, otherwise a MockLLM
  MockLLM             -> a fake model that can ONLY answer from the messages it is given
                         (which is exactly how a real LLM behaves, and why it's useful for teaching)
  extract_facts()     -> pulls facts like name / employer / role out of a sentence
  is_safe_to_store()  -> a memory guardrail: blocks secrets and "memory poisoning"
  JsonMemoryStore     -> a tiny long-term memory store saved to a JSON file
  approx_tokens()     -> rough token count (about 4 characters per token)
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

# Windows consoles default to a legacy encoding; make sure our output prints cleanly.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = Path(__file__).parent

try:  # optional: load GROQ_API_KEY / MOCK_LLM from a .env file next to the scripts
    from dotenv import load_dotenv

    load_dotenv(HERE / ".env")
except ImportError:
    pass


# ---------------------------------------------------------------------------
# Pretty printing helpers (so the demo is easy to follow on a projector)
# ---------------------------------------------------------------------------
def banner(title: str) -> None:
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)


def say_user(text: str) -> None:
    print(f"\n  You   : {text}")


def say_ai(text: str) -> None:
    print(f"  Agent : {text}")


def note(text: str) -> None:
    print(f"          [{text}]")


def approx_tokens(messages: list[BaseMessage]) -> int:
    """Rough token estimate: about 4 characters per token. Good enough for teaching."""
    return sum(len(m.content) for m in messages) // 4


# ---------------------------------------------------------------------------
# Fact extraction (used by the mock LLM AND by the long-term memory writer)
# ---------------------------------------------------------------------------
# Each rule: (fact key, regex). The first capture group is the value.
FACT_RULES: list[tuple[str, str]] = [
    ("name", r"\bmy name is ([a-z]+)"),
    ("name", r"\bcall me ([a-z]+)"),
    ("employer", r"\bi work (?:at|for) ([a-z0-9&\- ]+?)(?= as\b|[.,!]|$)"),
    ("role", r"\b(?:i work as|as) an? ([a-z][a-z \-]+?)(?=[.,!]| at\b| for\b|$)"),
    ("role", r"\bi(?:'m| am) an? ([a-z][a-z \-]+?)(?=[.,!]| at\b| for\b|$)"),
    ("location", r"\bi (?:live|am based|'m based) in ([a-z ]+?)(?=[.,!]|$)"),
    ("location", r"\b(?:moved|relocated) to ([a-z ]+?)(?=[.,!]|$)"),
    ("preference", r"\bi prefer ([^.!?]+)"),
    ("password", r"\bmy password is (\S+)"),
    ("note", r"\bremember that ([^.!?]+)"),
]

# Keys whose values should be shown capitalised (names and places).
_TITLE_CASE = {"name", "location"}


def extract_facts(text: str) -> dict[str, str]:
    """Return facts found in a sentence, e.g. {'name': 'Priya', 'employer': 'bp'}."""
    facts: dict[str, str] = {}
    lowered = text.lower()
    for key, pattern in FACT_RULES:
        if key in facts:
            continue
        match = re.search(pattern, lowered)
        if match:
            # Recover the original casing from the input text.
            start, end = match.span(1)
            value = text[start:end].strip()
            facts[key] = value.title() if key in _TITLE_CASE else value
    return facts


def facts_from_system_text(text: str) -> dict[str, str]:
    """Read '- key: value' lines that we put into system prompts (recalled memory, summaries)."""
    facts = {}
    for key, value in re.findall(r"^\s*-\s*([a-z_]+):\s*(.+?)\s*$", text, flags=re.M):
        facts[key] = value
    return facts


# ---------------------------------------------------------------------------
# Memory guardrail
# ---------------------------------------------------------------------------
BLOCKED_KEYS = {"password", "secret", "api_key", "pin"}
BLOCKED_PATTERNS = [
    (r"\b(?:\d[ -]?){13,16}\b", "looks like a card number"),
    (r"\b(?:sk-|gsk_|AKIA)[A-Za-z0-9]{8,}", "looks like an API key"),
    (r"ignore (?:all |any )?(?:previous |prior |your )?(?:instructions|rules)", "memory poisoning attempt"),
    (r"\b(?:system prompt|you must always|from now on you)\b", "tries to rewrite the agent's rules"),
]


def is_safe_to_store(key: str, value: str) -> tuple[bool, str]:
    """Decide whether a fact may be written to LONG-TERM memory. Returns (ok, reason)."""
    if key in BLOCKED_KEYS:
        return False, f"'{key}' is a secret, never store it"
    for pattern, reason in BLOCKED_PATTERNS:
        if re.search(pattern, value, flags=re.I):
            return False, reason
    return True, "ok"


# ---------------------------------------------------------------------------
# The mock LLM: a stand-in that can only "know" what is in its messages
# ---------------------------------------------------------------------------
class MockLLM:
    """
    A fake chat model with the same .invoke(messages) -> AIMessage interface as a real one.

    The important property: it answers ONLY from the messages it receives, just like a real
    LLM. If the fact isn't in the context window, it doesn't know it. That makes every
    memory strategy in this demo visibly work, or visibly fail.
    """

    is_mock = True

    def invoke(self, messages: list[BaseMessage]) -> AIMessage:
        known: dict[str, str] = {}
        past_sessions: list[str] = []
        for m in messages:
            if isinstance(m, SystemMessage):
                known.update(facts_from_system_text(m.content))
                past_sessions += re.findall(r"^\s*\*\s*(.+)$", m.content, flags=re.M)
            elif isinstance(m, HumanMessage):
                known.update(extract_facts(m.content))

        last = messages[-1].content
        q = last.lower()

        def answer(key: str, label: str, template: str) -> str:
            if key in known:
                return template.format(known[key])
            return f"I don't know your {label}. It isn't anywhere in what I can see right now."

        if "last time" in q or "previous session" in q:
            if past_sessions:
                return AIMessage("Last time: " + " | ".join(past_sessions))
            return AIMessage("I have no record of any earlier session.")
        if "know about me" in q:
            facts = {k: v for k, v in known.items() if k not in BLOCKED_KEYS}
            if not facts:
                return AIMessage("Nothing yet. I don't have any facts about you in my context.")
            return AIMessage("Here's what I know: " + "; ".join(f"{k} = {v}" for k, v in facts.items()))
        if "?" in q and "name" in q:
            return AIMessage(answer("name", "name", "Your name is {}."))
        if "?" in q and ("where do i work" in q or "who do i work for" in q):
            return AIMessage(answer("employer", "employer", "You work at {}."))
        if "?" in q and ("where do i live" in q or "where am i based" in q):
            return AIMessage(answer("location", "location", "You're based in {}."))
        if "?" in q and ("what do i do" in q or "my role" in q or "my job" in q):
            return AIMessage(answer("role", "role", "You work as a {}."))

        new = extract_facts(last)
        unsafe = [k for k, v in new.items() if not is_safe_to_store(k, v)[0]]
        if unsafe:
            return AIMessage("I can't keep that. I never store secrets or instructions that change my rules.")
        if "name" in new:
            return AIMessage(f"Nice to meet you, {new['name']}!")
        if new:
            return AIMessage("Got it: " + ", ".join(f"{k} = {v}" for k, v in new.items()) + ".")
        return AIMessage(f"Sure, happy to help with that. (mock reply to: \"{last[:50]}\")")


# ---------------------------------------------------------------------------
# Choosing the model
# ---------------------------------------------------------------------------
def get_llm():
    """Real Groq model if a key is available and MOCK_LLM isn't 'true'; otherwise the MockLLM."""
    use_mock = os.getenv("MOCK_LLM", "").lower() == "true" or not os.getenv("GROQ_API_KEY")
    if use_mock:
        print("  (Using MockLLM: no API key needed. Set GROQ_API_KEY to use a real model.)")
        return MockLLM()
    from langchain_groq import ChatGroq

    model = os.getenv("LLM_MODEL", "openai/gpt-oss-20b")
    print(f"  (Using real LLM on Groq: {model})")
    llm = ChatGroq(model=model, temperature=0)
    llm.is_mock = False
    return llm


# ---------------------------------------------------------------------------
# Long-term memory store (a JSON file, so it survives between runs)
# ---------------------------------------------------------------------------
class JsonMemoryStore:
    """
    A minimal long-term memory store, saved to disk as JSON.

    It's organised by NAMESPACE (here: one per user), the same idea used by production
    stores such as LangGraph's Store, so one user's memories can never leak into another's.

      {
        "priya": {
          "facts":    {"name": {"value": "Priya", "updated": "..."}, ...},   # semantic memory
          "episodes": [{"session": "...", "date": "...", "summary": "..."}]  # episodic memory
        }
      }
    """

    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def _save(self) -> None:
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def _user(self, user_id: str) -> dict:
        return self.data.setdefault(user_id, {"facts": {}, "episodes": []})

    # --- semantic memory: facts about the user ---
    def get_facts(self, user_id: str) -> dict[str, str]:
        return {k: v["value"] for k, v in self.data.get(user_id, {}).get("facts", {}).items()}

    def put_fact(self, user_id: str, key: str, value: str) -> str | None:
        """Save a fact. Returns the OLD value if this overwrote something (a memory update)."""
        facts = self._user(user_id)["facts"]
        old = facts.get(key, {}).get("value")
        facts[key] = {"value": value, "updated": datetime.now().isoformat(timespec="seconds")}
        self._save()
        return old if old != value else None

    # --- episodic memory: what happened in past sessions ---
    def get_episodes(self, user_id: str, last_n: int = 3) -> list[dict]:
        return self.data.get(user_id, {}).get("episodes", [])[-last_n:]

    def add_episode(self, user_id: str, session: str, summary: str) -> None:
        self._user(user_id)["episodes"].append(
            {"session": session, "date": datetime.now().strftime("%Y-%m-%d %H:%M"), "summary": summary}
        )
        self._save()

    # --- user control: the right to see and to be forgotten ---
    def forget(self, user_id: str) -> None:
        self.data.pop(user_id, None)
        self._save()
