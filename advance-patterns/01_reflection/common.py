"""
Shared helpers for the Reflection demos: an essay writer that critiques and rewrites itself.

Everything here is deliberately small and readable, so you can open it in class.

  TOPIC / make_task()  -> the essay task the writer is given
  RUBRIC               -> the EXPLICIT criteria the critic scores (1-5 each)
  hard_checks()        -> deterministic checks (word count, paragraphs, filler phrases).
                          These are FACTS, not opinions: the "grounded" part of the critic.

  The LLM "skills" the demos are built from:
     write_draft()   Generator, round 1   write the first draft
     critique()      Critic               score the draft against the rubric, list issues + fixes
     revise()        Generator, round 2+  rewrite the draft using the critique
     self_review()   Naive self-critique  the SAME call reviews and rewrites its own work

  Each skill builds a real prompt. If GROQ_API_KEY is set, the prompt goes to a real LLM on
  Groq. Otherwise a small rule-based MOCK answers instead, so the demo runs offline and free.
  Either way, STATS counts the LLM calls and tokens, so you can compare the cost of each approach.
"""

from __future__ import annotations

import json
import os
import re
import sys
import textwrap
from pathlib import Path
from typing import Callable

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


def step(label: str, text: str) -> None:
    """One line of the trace, e.g.  step('CRITIC', 'score 3.2 / 5')."""
    print(f"  {label:<10} {text}")


def show_essay(title: str, essay: str) -> None:
    """Print an essay in a box, wrapped to fit the screen."""
    head = f"{title} ({word_count(essay)} words)"
    print(f"\n  ┌─ {head} " + "─" * max(0, 67 - len(head)))
    for para in paragraphs(essay):
        for line in textwrap.wrap(para, 68):
            print(f"  │ {line}")
        print("  │")
    print("  └" + "─" * 70)


def show_critique(c: dict) -> None:
    """Print the rubric scores and the issues the critic found."""
    bars = "  ".join(f"{k} {v}/5" for k, v in c["scores"].items())
    step("SCORES", bars)
    verdict = "ACCEPTABLE" if c["acceptable"] else "NEEDS WORK"
    step("OVERALL", f"{c['overall']:.1f} / 5   ->  {verdict}  (pass mark {PASS_SCORE}, and no major issues)")
    for i in c["issues"]:
        tag = "check " if i.get("source") == "check" else "critic"
        step("", f"[{i['severity']:<5}] ({tag}) {i['criterion']}: {i['problem']}")
        if i.get("fix"):
            step("", f"{'':<17}fix -> {i['fix']}")


# ---------------------------------------------------------------------------
# The task and the rubric
# ---------------------------------------------------------------------------
TOPIC = "Should companies adopt a four-day work week?"
TARGET_WORDS = 300
MIN_WORDS, MAX_WORDS = 200, 450
MIN_PARAGRAPHS = 4
PASS_SCORE = 4.0  # overall rubric average needed to stop


def make_task(topic: str) -> str:
    return (
        f"Write a persuasive essay of about {TARGET_WORDS} words, in 4-5 paragraphs, on this question: "
        f"{topic} Take a clear position."
    )


# The critic checks against EXPLICIT criteria, never just "is this good?".
RUBRIC: dict[str, str] = {
    "thesis": "The opening paragraph states a clear, arguable position.",
    "evidence": "Each claim is backed by concrete specifics: examples, figures or named cases.",
    "counter": "The essay addresses the strongest opposing view and answers it.",
    "structure": "Intro, body paragraphs and a conclusion; each paragraph has one job; it flows logically.",
    "style": "Concise and direct: no filler, clichés or vague intensifiers ('very', 'basically').",
}

# Phrases a style guide would ban. Checked by code, so the critic can't miss them.
FILLER_PHRASES = [
    "in today's fast-paced world", "it goes without saying", "basically", "very",
    "a lot", "at the end of the day", "needless to say", "in this day and age",
]


def word_count(text: str) -> int:
    return len(re.findall(r"\b[\w'’-]+\b", text))


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]


def find_fillers(text: str) -> list[str]:
    """Whole-word match, so 'very' doesn't fire on 'every'."""
    return [f for f in FILLER_PHRASES if re.search(rf"\b{re.escape(f)}\b", text, re.I)]


def hard_checks(essay: str) -> list[dict]:
    """Deterministic checks. A critic grounded in facts beats a critic with only opinions."""
    issues = []
    n = word_count(essay)
    if not MIN_WORDS <= n <= MAX_WORDS:
        issues.append({"criterion": "structure", "severity": "major", "source": "check",
                       "problem": f"{n} words; the task asks for about {TARGET_WORDS} ({MIN_WORDS}-{MAX_WORDS}).",
                       "fix": "Develop the argument further." if n < MIN_WORDS else "Cut repetition."})
    p = len(paragraphs(essay))
    if p < MIN_PARAGRAPHS:
        issues.append({"criterion": "structure", "severity": "major", "source": "check",
                       "problem": f"only {p} paragraph(s); the task asks for 4-5.",
                       "fix": "Give each main point its own paragraph and add a conclusion."})
    found = find_fillers(essay)
    if found:
        issues.append({"criterion": "style", "severity": "minor", "source": "check",
                       "problem": "filler phrases: " + ", ".join(f"'{f}'" for f in found),
                       "fix": "Delete them or replace them with something specific."})
    return issues


# ---------------------------------------------------------------------------
# The LLM: real (Groq) or mock, plus a cost counter
# ---------------------------------------------------------------------------
STATS = {"llm_calls": 0, "tokens": 0}


def reset_stats() -> None:
    STATS.update(llm_calls=0, tokens=0)


_LLM = None
_MOCK = None


def is_mock() -> bool:
    get_llm()
    return bool(_MOCK)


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
            _LLM = ChatGroq(model=model, temperature=0.3)
    return _LLM


def _ask(prompt: str, mock: Callable[[], str]) -> str:
    """Send a prompt to the LLM (or the mock) and count the cost: input + output tokens."""
    llm = get_llm()
    STATS["llm_calls"] += 1
    if _MOCK:
        reply = mock()
    else:
        from langchain_core.messages import HumanMessage

        reply = llm.invoke([HumanMessage(prompt)]).content.strip()
    STATS["tokens"] += (len(prompt) + len(reply)) // 4  # about 4 characters per token
    return reply


def _parse_json(reply: str) -> dict | None:
    """LLMs often wrap JSON in ```json fences or add a sentence. Grab the outermost {...}."""
    match = re.search(r"\{.*\}", reply, re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------------------
# The skills
# ---------------------------------------------------------------------------
def write_draft(task: str) -> str:
    """Generator, round 1. A plain prompt: this is what a single LLM call gives you."""
    prompt = f"{task}\n\nReturn only the essay, with a blank line between paragraphs. No title."
    return _ask(prompt, mock=lambda: _mock_essay(set()))


def critique(task: str, essay: str) -> dict:
    """Critic. Scores the essay against the RUBRIC and returns STRUCTURED feedback:

        {"scores": {...}, "overall": 3.4, "acceptable": False,
         "issues": [{"criterion", "severity", "problem", "fix", "source"}]}

    Two sources of feedback are merged:
      * the LLM's judgement against the rubric   (opinion, but criteria-driven and specific)
      * hard_checks()                            (facts: word count, paragraphs, filler)
    `acceptable` is decided by CODE from the scores, not by asking the model "is it good?".
    """
    rubric = "\n".join(f"- {k}: {v}" for k, v in RUBRIC.items())
    keys = ", ".join(f'"{k}": <1-5>' for k in RUBRIC)
    prompt = (
        "You are a demanding writing tutor marking a short persuasive essay. Do not praise. "
        "Score it 1-5 on each rubric criterion. For every criterion scored below 5, list at least one "
        "issue: quote or point to the exact sentence, and say concretely how to fix it.\n"
        "Severity: 'major' = the essay fails that criterion; 'minor' = polish.\n\n"
        f"Task given to the writer: {task}\n\nRubric:\n{rubric}\n\n"
        "Return ONLY JSON in this shape:\n"
        f'{{"scores": {{{keys}}}, "issues": [{{"criterion": "<rubric key>", "severity": "major|minor", '
        '"problem": "...", "fix": "..."}]}\n\n'
        f'Essay:\n"""\n{essay}\n"""'
    )
    data = _parse_json(_ask(prompt, mock=lambda: json.dumps(_mock_critique(essay)))) or {}

    scores = {}
    for k in RUBRIC:
        try:
            scores[k] = max(1, min(5, int(data.get("scores", {}).get(k, 3))))
        except (TypeError, ValueError):
            scores[k] = 3
    issues = [
        {"criterion": str(i.get("criterion", "?")), "severity": "major" if i.get("severity") == "major" else "minor",
         "problem": str(i.get("problem", "")), "fix": str(i.get("fix", "")), "source": "critic"}
        for i in data.get("issues", []) if isinstance(i, dict)
    ]
    if not data:
        issues.append({"criterion": "?", "severity": "minor", "source": "critic",
                       "problem": "the critic's reply was not valid JSON, so default scores were used", "fix": ""})
    issues += hard_checks(essay)

    overall = sum(scores.values()) / len(scores)
    acceptable = overall >= PASS_SCORE and not any(i["severity"] == "major" for i in issues)
    return {"scores": scores, "overall": overall, "acceptable": acceptable, "issues": issues}


def revise(task: str, essay: str, feedback: dict) -> str:
    """Generator, round 2+. Gets the ORIGINAL task (to avoid drift), its draft and the critique."""
    notes = "\n".join(
        f"- [{i['severity']}] {i['criterion']}: {i['problem']}" + (f" Fix: {i['fix']}" if i["fix"] else "")
        for i in sorted(feedback["issues"], key=lambda i: i["severity"] != "major")
    )
    prompt = (
        "You are revising your own persuasive essay using an editor's notes.\n\n"
        f"Original task (stay on it): {task}\n\n"
        f'Your previous draft:\n"""\n{essay}\n"""\n\n'
        f"Editor's notes:\n{notes}\n\n"
        "Fix every MAJOR issue, and the minor ones where it's easy. Keep what already works. "
        "If a note is wrong, ignore it. Do not invent statistics: if you are not sure a figure is real, "
        "use a concrete example or clear reasoning instead.\n"
        "Return only the revised essay, with a blank line between paragraphs. No title, no commentary."
    )
    return _ask(prompt, mock=lambda: _mock_revise(essay, feedback))


def self_review(task: str, essay: str) -> tuple[str, bool, str]:
    """Naive self-critique: ONE call, same model, 'review your answer and improve it'.
    No rubric, no separate critic persona, no checks. Returns (review, changed, essay)."""
    prompt = (
        "Here is an essay you wrote. Review it and improve it if needed.\n\n"
        f"Task: {task}\n\n"
        f'Essay:\n"""\n{essay}\n"""\n\n'
        "Reply in exactly this format:\nREVIEW: <one or two sentences>\nCHANGED: yes|no\nESSAY:\n<the essay>"
    )
    reply = _ask(prompt, mock=lambda: _mock_self_review(essay))
    review = re.search(r"REVIEW:\s*(.*?)\s*(?:CHANGED:|$)", reply, re.S)
    changed = re.search(r"CHANGED:\s*(\w+)", reply)
    new_essay = reply.split("ESSAY:", 1)[1].strip() if "ESSAY:" in reply else essay
    return (
        review.group(1).strip() if review else reply[:120],
        bool(changed) and changed.group(1).lower().startswith("y"),
        new_essay or essay,
    )


# ---------------------------------------------------------------------------
# The MOCK writer and critic.
# The essay is built from paragraphs; each rubric criterion can be "weak" or "fixed".
# The mock critic judges the TEXT with simple rules, and the mock reviser fixes the
# top 3 issues per round, like a writer working through the editor's most important notes.
# The mock only knows one topic (the four-day week), whatever topic you pass in.
# ---------------------------------------------------------------------------
_INTRO = {
    False: "In today's fast-paced world, the way we work is changing a lot. The four-day work week is a very "
           "interesting topic that many people are talking about. There are many different opinions, and it is "
           "basically a complex issue.",
    True: "Most office workers already know that Friday afternoon is rarely their most productive time. "
          "Companies should adopt a four-day work week, with no cut in pay, because it keeps output steady, "
          "makes staff healthier and helps firms hire and keep good people.",
}
_BENEFITS = {
    False: "A shorter week is good for workers. People feel happier and less tired, and this is very "
           "important. Happy workers basically do better work, so companies would benefit a lot too.",
    True: "The evidence on productivity is encouraging. In a 2022 UK trial of 61 companies, most firms kept "
          "the four-day week after the trial ended, and revenue stayed broadly flat. Microsoft Japan reported "
          "a sharp rise in sales per employee during its 2019 test. Fewer hours forced teams to cut long "
          "meetings and low-value work.",
}
_PEOPLE = ("The benefits also show up in people and hiring. Staff in the UK trial reported less burnout and took "
           "fewer sick days. A four-day week is also a perk rivals find hard to match, which makes it easier to "
           "recruit and keep skilled people.")
_COUNTER = ("Critics argue that the model does not suit every business: a hospital or a call centre cannot "
            "simply close on Fridays, and some trial firms found the compressed week stressful. These are real "
            "limits, but they argue for flexible design, such as staggered days off or rotas, rather than "
            "rejecting the idea. The goal is fewer hours with the same output, not the same hours squeezed into four days.")
_WEAK_ENDING = "So, it goes without saying that the four-day week has good and bad points, and every company has to decide for itself."
_CONCLUSION = ("In conclusion, the four-day week is not a perk for the few but a practical way to work smarter. "
               "The early evidence shows that most firms that try it keep it. Companies should run a time-limited "
               "pilot, measure output honestly and let the results decide.")
_FILLER_FIXES = {
    "In today's fast-paced world, the way we work is changing a lot.": "The way we work is changing.",
    "a very interesting topic": "a live debate",
    "it is basically a complex issue": "the question is not simple",
    "and this is very important": "which matters",
    "basically ": "",
    " a lot too": " too",
    "So, it goes without saying that": "Overall,",
}


def _mock_essay(fixed: set[str]) -> str:
    parts = [_INTRO["thesis" in fixed], _BENEFITS["evidence" in fixed]]
    if "structure" in fixed:
        parts.append(_PEOPLE)
    if "counter" in fixed:
        parts.append(_COUNTER)
    parts.append(_CONCLUSION if "structure" in fixed else _WEAK_ENDING)
    essay = "\n\n".join(parts)
    if "style" in fixed:
        for old, new in _FILLER_FIXES.items():
            essay = essay.replace(old, new)
    return essay


def _mock_passes(essay: str) -> dict[str, bool]:
    """The mock critic's 'judgement': simple rules on the actual text."""
    paras = paragraphs(essay)
    return {
        "thesis": bool(paras) and bool(re.search(r"\bshould\b", paras[0])),
        "evidence": len(re.findall(r"\d+", essay)) >= 2,
        "counter": bool(re.search(r"\b(critics|opponents|sceptics|skeptics)\b", essay, re.I)),
        "structure": len(paras) >= MIN_PARAGRAPHS and bool(re.match(r"(In conclusion|Ultimately|To sum up)", paras[-1])),
        "style": not find_fillers(essay),
    }


_MOCK_ISSUES = {
    "thesis": ("The opening ('...a very interesting topic...') never says whether companies should do it.",
               "State your position in the first paragraph and preview the reasons."),
    "evidence": ("'People feel happier' and 'happy workers do better work' are claims with nothing behind them.",
                 "Add a named trial, a figure or a concrete example for each claim."),
    "counter": ("The essay never engages with the case against (cost, coverage, customer-facing roles).",
                "Add a paragraph that states the strongest objection and answers it."),
    "structure": ("The ending ('good and bad points... decide for itself') abandons the argument; no real conclusion.",
                  "Give each reason its own paragraph and end with a conclusion that restates the position."),
    "style": ("Vague intensifiers and clichés weaken the writing.", "Cut filler; prefer specific words."),
}
_MOCK_SCORES = {"thesis": (2, 5), "evidence": (1, 4), "counter": (1, 5), "structure": (2, 4), "style": (2, 4)}


def _mock_critique(essay: str) -> dict:
    passes = _mock_passes(essay)
    issues = [
        {"criterion": k, "severity": "major", "problem": _MOCK_ISSUES[k][0], "fix": _MOCK_ISSUES[k][1]}
        for k, ok in passes.items() if not ok and k != "style"  # filler is left to hard_checks()
    ]
    return {"scores": {k: _MOCK_SCORES[k][ok] for k, ok in passes.items()}, "issues": issues}


def _mock_revise(essay: str, feedback: dict) -> str:
    fixed = {k for k, ok in _mock_passes(essay).items() if ok}
    todo = []
    for i in sorted(feedback["issues"], key=lambda i: i["severity"] != "major"):
        if i["criterion"] in RUBRIC and i["criterion"] not in fixed and i["criterion"] not in todo:
            todo.append(i["criterion"])
    return _mock_essay(fixed | set(todo[:3]))


def _mock_self_review(essay: str) -> str:
    """The classic failure: the model approves its own work and only polishes the wording."""
    passes = _mock_passes(essay)
    if not passes["style"]:
        fixed = {k for k, ok in passes.items() if ok} | {"style"}
        return ("REVIEW: The essay is clear, balanced and well organised. I tightened the wording by removing "
                f"some filler.\nCHANGED: yes\nESSAY:\n{_mock_essay(fixed)}")
    return f"REVIEW: The essay is in good shape. No further changes needed.\nCHANGED: no\nESSAY:\n{essay}"
