"""
Shared helpers for the Self-RAG demos.

Everything here is deliberately small and readable, so you can open it in class.

  KNOWLEDGE_BASE     -> a tiny, fictional employee handbook ("Northwind Energy")
  retrieve()         -> a simple keyword retriever. It stands in for a vector database, and
                        like one it ALWAYS returns top-k chunks, even if none are relevant.
  QUESTIONS          -> the demo questions, each with the answer we expect

  The LLM "skills" that RAG and Self-RAG are built from:
     generate()          write an answer from the retrieved chunks
     decide_retrieval()  [Retrieve]  do I need to look anything up at all?
     grade_document()    [ISREL]     is this chunk relevant to the question?
     check_grounded()    [ISSUP]     is every claim in my answer supported by the chunks?
     check_useful()      [ISUSE]     does my answer actually answer the question?
     rewrite_query()                 rephrase the question so retrieval finds better chunks

  Each skill builds a real prompt. If GROQ_API_KEY is set, the prompt goes to a real LLM on
  Groq. Otherwise a small rule-based MOCK answers instead, so the demo runs offline and free.
  Either way, STATS counts the LLM calls and tokens, so you can compare the cost of RAG vs Self-RAG.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# Windows consoles default to a legacy encoding; make sure our output prints cleanly.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# Corporate networks often inspect HTTPS with their own certificate, which Python doesn't
# trust by default ("CERTIFICATE_VERIFY_FAILED"). truststore uses the OS certificate store.
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:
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
    print("\n" + "=" * 74)
    print(f"  {title}")
    print("=" * 74)


def say_user(text: str) -> None:
    print(f"\n  You   : {text}")


def say_ai(text: str) -> None:
    print(f"  Agent : {text}")


def step(label: str, text: str) -> None:
    """One line of the pipeline trace, e.g.  step('RETRIEVE', '2 chunks')."""
    print(f"          {label:<10} {text}")


# ---------------------------------------------------------------------------
# The knowledge base: a fictional employee handbook, split into chunks
# ---------------------------------------------------------------------------
# Order matters a little: when NO chunk matches, a keyword/vector retriever still returns the
# first top-k, which is exactly the "always returns something" behaviour we want to show.
KNOWLEDGE_BASE: list[dict[str, str]] = [
    {"id": "remote-work", "text": "Employees may work from home up to 3 days per week, with their manager's approval. "
                                   "Working abroad needs written approval from HR."},
    {"id": "travel-booking", "text": "All travel must be booked through the Northwind travel portal at least 14 days in advance. "
                                      "Flights under 6 hours are booked in economy class."},
    {"id": "expenses", "text": "Expense claims must be submitted within 30 days. "
                                "A receipt is required for every item over £10."},
    {"id": "annual-leave", "text": "Full-time employees get 25 days of annual leave per year, plus public holidays. "
                                    "Up to 5 unused days can be carried over to next year."},
    {"id": "laptops", "text": "Company laptops are replaced every 4 years. "
                               "Report a lost or stolen laptop to the IT service desk within 24 hours."},
    {"id": "travel-meals", "text": "Staff on a business trip can claim a meal allowance (per diem) of £45 per day. "
                                    "Alcohol is never reimbursed."},
    {"id": "learning", "text": "Every employee has a learning budget of £1,000 per year for courses, books and conferences."},
]

# The demo questions. `expect`: any of these strings means a correct answer.
# `forbid`: if any of these appear, the answer is wrong (e.g. a stale, hallucinated number).
# Real models phrase "I don't know" in many ways, so we match common fragments of a refusal.
REFUSALS = [
    "couldn't find", "could not find", "can't find", "cannot find", "don't know", "do not know",
    "can't give", "cannot give", "can't answer", "cannot answer", "unable to", "no information",
    "not in the", "doesn't say", "does not say", "doesn't mention", "does not mention", "not mentioned",
    "doesn't cover", "does not cover", "not covered", "doesn't contain", "does not contain",
    "doesn't specify", "does not specify", "not specified", "no mention",
]
QUESTIONS: list[dict] = [
    {"q": "Hi there! How are you today?", "expect": None, "why": "small talk: no lookup needed"},
    {"q": "How many days a week can I work from home?", "expect": ["3 days", "three days"], "why": "easy: the words match the handbook"},
    {"q": "How much can I spend on food when travelling?", "expect": ["£45", "45"], "why": "vocabulary mismatch: handbook says 'meal allowance', not 'food'"},
    {"q": "How often are laptops replaced?", "expect": ["4 years", "four years"], "forbid": ["3 years", "three years"],
     "why": "the model 'already knows' a different (stale) answer"},
    {"q": "How much parental leave do I get?", "expect": REFUSALS, "forbid": ["25 days"],
     "why": "NOT in the handbook: the honest answer is 'I don't know'"},
]


# ---------------------------------------------------------------------------
# A tiny keyword retriever (stands in for embeddings + a vector DB)
# ---------------------------------------------------------------------------
STOPWORDS = set(
    "a an the is are am was were be been do does did i me my we you your our it its of to in on at for "
    "from with and or but if when what which who whom how many much often can could should would will "
    "get got there here this that these those per up any all every some about as by so".split()
)


def stem(word: str) -> str:
    """Very rough stemming: 'travelling' -> 'travel', 'laptops' -> 'laptop'."""
    if word.endswith("ing") and len(word) > 6:
        word = word[:-3]
        if len(word) > 3 and word[-1] == word[-2]:  # travell -> travel
            word = word[:-1]
    elif word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        word = word[:-1]
    return word


def words(text: str) -> set[str]:
    """The meaningful words in a text, lower-cased and stemmed."""
    return {stem(w) for w in re.findall(r"[a-z0-9£]+", text.lower()) if w not in STOPWORDS}


def retrieve(query: str, k: int = 2) -> list[dict]:
    """Return the top-k chunks by word overlap. Like a vector DB, it always returns k results."""
    STATS["retrievals"] += 1
    q = words(query)
    scored = [{**doc, "score": len(q & words(doc["text"]))} for doc in KNOWLEDGE_BASE]
    return sorted(scored, key=lambda d: -d["score"])[:k]  # stable sort: ties keep KB order


def context_text(docs: list[dict]) -> str:
    return "\n".join(f"[{d['id']}] {d['text']}" for d in docs)


# ---------------------------------------------------------------------------
# The LLM: real (Groq) or mock, plus a cost counter
# ---------------------------------------------------------------------------
STATS = {"llm_calls": 0, "retrievals": 0, "tokens": 0}


def reset_stats() -> None:
    STATS.update(llm_calls=0, retrievals=0, tokens=0)


_LLM = None
_MOCK = None


def get_llm():
    """Create the model once. Real Groq model if a key is set and MOCK_LLM isn't 'true'."""
    global _LLM, _MOCK
    if _MOCK is None:
        _MOCK = os.getenv("MOCK_LLM", "").lower() == "true" or not os.getenv("GROQ_API_KEY")
        if _MOCK:
            print("  (Using the mock LLM: no API key needed. Set GROQ_API_KEY to use a real model.)")
        else:
            from langchain_groq import ChatGroq

            model = os.getenv("LLM_MODEL", "openai/gpt-oss-20b")
            print(f"  (Using real LLM on Groq: {model})")
            _LLM = ChatGroq(model=model, temperature=0)
    return _LLM


def _ask(prompt: str) -> str | None:
    """Send a prompt to the LLM and count the cost. Returns None in mock mode."""
    llm = get_llm()
    STATS["llm_calls"] += 1
    STATS["tokens"] += len(prompt) // 4  # about 4 characters per token
    if _MOCK:
        return None
    from langchain_core.messages import HumanMessage

    return llm.invoke([HumanMessage(prompt)]).content.strip()


def _yes(reply: str) -> bool:
    return reply.strip().lower().lstrip("*\"' ").startswith("yes")


# ---------------------------------------------------------------------------
# What the MOCK "understands". A real LLM knows that food ~ meal, so it can judge relevance
# even when the words differ. The mock fakes that with a small dictionary of concepts.
# ---------------------------------------------------------------------------
CONCEPTS: dict[str, set[str]] = {
    name: {stem(w) for w in ws}
    for name, ws in {
        "food": {"food", "meal", "meals", "eat", "eating", "lunch", "dinner", "diem"},
        "travel": {"travel", "travelling", "trip", "trips", "flight", "flights", "abroad"},
        "money": {"spend", "cost", "allowance", "budget", "claim", "pay"},
        "remote": {"home", "remote", "remotely", "wfh"},
        "leave": {"leave", "holiday", "holidays", "vacation"},
        "parental": {"parental", "maternity", "paternity", "baby"},
        "laptop": {"laptop", "laptops", "computer", "device"},
        "learning": {"learning", "course", "courses", "training", "conference"},
    }.items()
}

# The model's "training data": things it believes from the internet, which may be wrong for
# THIS company. Real LLMs mix this kind of prior knowledge into answers all the time.
PRIOR_BELIEFS = {"laptop": "Laptops are usually replaced every 3 years."}


def concepts_in(text: str) -> set[str]:
    w = words(text)
    return {name for name, vocab in CONCEPTS.items() if w & vocab}


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d[\d,]*", text))


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def _best_sentence(question: str, docs: list[dict]) -> tuple[str, int]:
    q = words(question) | set().union(*(CONCEPTS[c] for c in concepts_in(question)))
    candidates = [(s, len(q & words(s))) for d in docs for s in _sentences(d["text"])]
    return max(candidates, key=lambda c: c[1]) if candidates else ("", 0)


def normalise(text: str) -> str:
    """Lower-case and tidy an LLM answer before matching strings in it. Real LLMs often write
    "4 years" with a narrow no-break space (U+202F), use curly apostrophes (doesn’t) or add
    **markdown bold**. Without this, correct answers get scored as WRONG."""
    text = text.replace("’", "'").replace("‘", "'").replace("*", "")
    return re.sub(r"\s+", " ", text).lower()


def is_refusal(answer: str) -> bool:
    """True if the answer is an honest 'I don't know'."""
    a = normalise(answer)
    return any(r in a for r in REFUSALS)


def _is_small_talk(text: str) -> bool:
    return bool(re.search(r"^\s*(hi|hello|hey|thanks|thank you|good (morning|afternoon))\b|how are you", text, re.I))


# ---------------------------------------------------------------------------
# The skills
# ---------------------------------------------------------------------------
NOT_FOUND = "I couldn't find that in the Northwind handbook, so I won't guess. Please check with HR."


def generate(question: str, docs: list[dict], strict: bool = False) -> str:
    """Write an answer. strict=True: use ONLY the chunks, and say so if they don't contain it."""
    if docs:
        rules = (
            "Use ONLY the context below. Do not add anything from your own knowledge. "
            "If the context does not contain the answer, say you don't know."
            if strict
            else "Use the following context to help answer the question."
        )
        prompt = f"{rules} Answer in one or two short sentences.\n\nContext:\n{context_text(docs)}\n\nQuestion: {question}"
    else:
        prompt = f"Reply briefly and helpfully, as an HR assistant for Northwind Energy.\n\n{question}"

    reply = _ask(prompt)
    if reply is not None:
        return reply

    # --- mock behaviour ---
    if not docs:
        return "Hello! I'm the Northwind HR assistant. Ask me anything about company policy."
    sentence, overlap = _best_sentence(question, docs)
    if overlap == 0:
        return "Hello! How can I help?" if _is_small_talk(question) else "The documents don't say."
    if strict:
        return sentence
    # Not strict: like a real LLM, it blends in what it "already knows" from training data.
    prior = [PRIOR_BELIEFS[c] for c in concepts_in(question) if c in PRIOR_BELIEFS]
    return " ".join(prior + [sentence])


def decide_retrieval(question: str) -> bool:
    """[Retrieve] Does answering this need the handbook at all?"""
    reply = _ask(
        "You are an HR assistant with access to the Northwind Energy employee handbook. "
        "Does answering the message below require looking up company policy? Answer only 'yes' or 'no'.\n\n"
        f"Message: {question}"
    )
    return (not _is_small_talk(question)) if reply is None else _yes(reply)


def grade_document(question: str, doc: dict) -> bool:
    """[ISREL] Is this chunk relevant, i.e. does it help answer the question?"""
    reply = _ask(
        "Does the document below contain information that helps answer the question? "
        "Be strict: sharing a keyword is not enough. Answer only 'yes' or 'no'.\n\n"
        f"Question: {question}\n\nDocument: {doc['text']}"
    )
    if reply is not None:
        return _yes(reply)
    needed = concepts_in(question)
    if not needed:
        return doc.get("score", 0) > 0
    return needed <= concepts_in(doc["text"])  # the chunk must cover EVERY topic the question asks about


def check_grounded(answer: str, docs: list[dict]) -> tuple[bool, str]:
    """[ISSUP] Is every claim in the answer supported by the chunks? Returns (ok, unsupported part)."""
    reply = _ask(
        "Is EVERY claim in the answer supported by the context? Answer 'yes', or 'no: <the unsupported claim>'.\n\n"
        f"Context:\n{context_text(docs)}\n\nAnswer: {answer}"
    )
    if reply is not None:
        return _yes(reply), reply.partition(":")[2].strip()
    ctx_words, ctx_numbers = words(context_text(docs)), _numbers(context_text(docs))
    for s in _sentences(answer):
        w = words(s)
        if not _numbers(s) <= ctx_numbers or len(w & ctx_words) < len(w) / 2:
            return False, s
    return True, ""


def check_useful(question: str, answer: str) -> bool:
    """[ISUSE] Does the answer actually address the question?"""
    reply = _ask(
        "Does the answer below actually answer the question? Answer only 'yes' or 'no'.\n\n"
        f"Question: {question}\n\nAnswer: {answer}"
    )
    if reply is not None:
        return _yes(reply)
    if is_refusal(answer):
        return False
    return bool(concepts_in(question) & concepts_in(answer)) or bool(words(question) & words(answer))


def rewrite_query(question: str) -> str:
    """Rephrase the question using the words a policy document would probably use."""
    reply = _ask(
        "Rewrite the question below as a search query for a company HR handbook. Use the formal "
        "policy vocabulary such a document would use (for example 'allowance', 'reimbursed'). "
        f"Return only the query.\n\nQuestion: {question}"
    )
    if reply is not None:
        return reply
    extra = set().union(*(CONCEPTS[c] for c in concepts_in(question)))
    return " ".join(sorted(words(question) | extra))


def judge(answer: str, item: dict) -> str:
    """Score an answer against the expected result: 'correct', 'WRONG' or 'n/a'."""
    if item.get("expect") is None:
        return "n/a"
    a = normalise(answer)
    if any(f.lower() in a for f in item.get("forbid", [])):
        return "WRONG"
    return "correct" if any(e.lower() in a for e in item["expect"]) else "WRONG"
