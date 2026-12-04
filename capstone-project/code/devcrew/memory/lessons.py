"""🧠 Long-term memory: "lessons learned" from past runs (Class 5).

    save_lesson(text, source)  WRITE path: guardrail first, then store (data/lessons.json)
    recall(query, k)           READ path: the k most similar lessons -> into the agent's prompt

Similarity is plain word overlap so it runs anywhere. A real system would use embeddings in a
vector store; the read path / write path / guardrail idea is exactly the same.
"""

from __future__ import annotations

import json
import re
import time

from devcrew import tracing
from devcrew.config import DATA
from devcrew.guardrails.memory_guard import check_memory_write

LESSONS_FILE = DATA / "lessons.json"
STOP = set("a an the and or of to in on for with is are be it this that as by at from our we you".split())


def _words(text: str) -> set[str]:
    words = {w.rstrip("s") for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and len(w) > 2}
    return words


def load() -> list[dict]:
    if not LESSONS_FILE.exists():
        return []
    return json.loads(LESSONS_FILE.read_text(encoding="utf-8"))


def clear() -> None:
    LESSONS_FILE.write_text("[]", encoding="utf-8")


def save_lesson(text: str, source: str) -> tuple[bool, str]:
    """Returns (saved, reason)."""
    with tracing.span("memory:write", source=source) as sp:
        reason = check_memory_write(text, source)
        if reason:
            sp["status"] = "blocked"
            sp["reason"] = reason
            return False, reason
        lessons = load()
        if any(l["text"] == text for l in lessons):
            return False, "already known"
        lessons.append({"text": text, "source": source, "saved_at": time.strftime("%Y-%m-%d")})
        LESSONS_FILE.write_text(json.dumps(lessons, indent=2), encoding="utf-8")
        return True, "saved"


def recall(query: str, k: int = 3, min_overlap: int = 2) -> list[str]:
    with tracing.span("memory:recall", query=query[:40]) as sp:
        q = _words(query)
        scored = [(len(q & _words(l["text"])), l["text"]) for l in load()]
        hits = [t for score, t in sorted(scored, reverse=True) if score >= min_overlap][:k]
        sp["result"] = f"{len(hits)} lessons"
        return hits


SEED_LESSON = ("Always rate-limit auth endpoints such as login and password reset "
               "(5 requests per 15 minutes); a past PR was rejected for this.")
