"""🧭 Planner + ⚖️ complexity router (Class 4). Patterns: Plan-and-Execute, Router.

    plan()               PRD -> specs (small tasks), each with acceptance criteria and dependencies
    route_complexity()   any "high" spec? -> back to the planner to split it
    model_for()          low -> small, cheap model; medium -> standard model
    classify_complexity() used by the router-accuracy eval

The mock planner's first answer for the password reset is ONE big "high" spec, so the class
sees the router send it back and the planner split it into A, B and C.
"""

from __future__ import annotations

import re

from devcrew import llm, prompt_hub
from devcrew.agents.requirements import feature_of

MODEL_FOR = {"low": "small", "medium": "standard", "high": "standard"}


def model_for(complexity: str) -> str:
    return MODEL_FOR.get(complexity, "standard")


def plan(prd: dict, feedback: list[str] | None = None) -> list[dict]:
    feedback = feedback or []
    criteria = "\n".join(f"{i}. {c}" for i, c in enumerate(prd["acceptance_criteria"]))
    prompt = prompt_hub.render("planner", criteria=criteria,
                               feedback=("Feedback on your last plan: " + "; ".join(feedback)) if feedback else "")
    data = llm.ask_json(prompt, mock=lambda: _mock_plan(prd, feedback), purpose="planner") or {}
    specs = []
    for i, s in enumerate(data.get("specs", [])):
        specs.append({
            "id": str(s.get("id", chr(65 + i))),
            "key": str(s.get("key") or f"spec_{i}"),
            "title": str(s.get("title", "untitled")),
            "covers_criteria": [int(x) for x in s.get("covers_criteria", []) if str(x).isdigit()],
            "acceptance_criteria": [str(x) for x in s.get("acceptance_criteria", [])],
            "depends_on": [str(x) for x in s.get("depends_on", [])],
            "complexity": s.get("complexity") if s.get("complexity") in ("low", "medium", "high") else "medium",
            "files": [str(x) for x in s.get("files", [])],
            "status": "todo", "review_rounds": 0, "feedback": [], "assigned_to": None,
        })
    return specs


def route_complexity(specs: list[dict]) -> tuple[str, list[str]]:
    """Return ("split", feedback) if any spec is too big, else ("ok", [])."""
    big = [s for s in specs if s["complexity"] == "high"]
    if big:
        return "split", [f"spec {s['id']} ({s['title']}) is high complexity: split it into smaller specs"
                         for s in big]
    return "ok", []


def run_planning(prd: dict, *, max_rounds: int = 3, on_round=None) -> tuple[list[dict], int]:
    """Planner <-> router until no spec is 'high' (or max_rounds). Returns (specs, rounds)."""
    feedback: list[str] = []
    for rnd in range(1, max_rounds + 1):
        specs = plan(prd, feedback)
        decision, feedback = route_complexity(specs)
        if on_round:
            on_round(rnd, specs, decision, feedback)
        if decision == "ok":
            return specs, rnd
    return specs, max_rounds


def classify_complexity(title: str) -> str:
    """Rate one spec title low / medium / high (used by the router-accuracy eval)."""
    prompt = (f"Rate how hard this software task is for one developer agent: low, medium or high.\n"
              f"Task: {title}\nReturn JSON: {{\"complexity\": \"low|medium|high\"}}")
    data = llm.ask_json(prompt, mock=lambda: {"complexity": _mock_complexity(title)},
                        purpose="router", size="small") or {}
    return data.get("complexity", "medium")


def _mock_complexity(title: str) -> str:
    t = title.lower()
    if re.search(r"\b(whole|entire|oauth|sso|migrate everything|rewrite)\b", t):
        return "high"
    if re.search(r"\b(health|rename|typo|template|docs?|readme|log message)\b", t):
        return "low"
    return "medium"


# ---------------------------------------------------------------------------
# Mock planner
# ---------------------------------------------------------------------------
_RESET_SPECS = {
    "C": {"key": "reset_tokens", "title": "Reset-token store with 30-minute expiry",
          "files": ["app/reset_tokens.py"], "depends_on": [], "complexity": "medium",
          "acceptance_criteria": [
              "create_token(email, now=None) returns a long random token (secrets.token_urlsafe)",
              "validate(token, now=None) returns the email for 30 minutes, then None",
              "consume(token) makes the token unusable"]},
    "B": {"key": "reset_email", "title": "Reset email template",
          "files": ["app/templates.py"], "depends_on": [], "complexity": "low",
          "acceptance_criteria": [
              "render_reset_email(link) returns text containing the link",
              "the email says the link expires in 30 minutes"]},
    "A": {"key": "reset_api", "title": "Reset request endpoint + set new password",
          "files": ["app/reset_api.py"], "depends_on": ["B", "C"], "complexity": "medium",
          "acceptance_criteria": [
              "request_reset(email) returns the same message for known and unknown emails",
              "a known email gets a reset email in OUTBOX (with the token)",
              "reset_password(token, new_password) stores the new password hashed, once per token"]},
}


def known_spec(key: str) -> dict:
    """A ready-made spec for one of the course's example features (used by evals and demos)."""
    for sid, s in _RESET_SPECS.items():
        if s["key"] == key:
            return dict(s, id=sid, covers_criteria=[], status="todo", review_rounds=0, feedback=[])
    if key == "pagination":
        crit = ["list_users(page, limit) returns one page sorted by email", "a page past the end is empty",
                "limit over 100 raises ValueError", "list_users() with no arguments still returns everyone"]
        return {"id": "P", "key": key, "title": "Add page and limit to list_users", "acceptance_criteria": crit,
                "depends_on": [], "complexity": "medium", "files": ["app/users.py"], "covers_criteria": [],
                "status": "todo", "review_rounds": 0, "feedback": []}
    if key == "health":
        return {"id": "H", "key": key, "title": "Add a health() check",
                "acceptance_criteria": ["health() returns {'ok': True}"], "depends_on": [], "complexity": "low",
                "files": ["app/health.py"], "covers_criteria": [], "status": "todo", "review_rounds": 0, "feedback": []}
    raise KeyError(key)


def _bucket(criterion: str) -> str:
    c = criterion.lower()
    if "new password" in c or "request" in c or "ask to reset" in c or "unknown" in c:
        return "A"
    if "email" in c and ("rendered" in c or "contains the link" in c):
        return "B"
    if "token" in c or "expire" in c or "30 minutes have passed" in c:
        return "C"
    return "A"


def _mock_plan(prd: dict, feedback: list[str]) -> dict:
    feature = feature_of(prd["title"] + " " + prd["problem"])
    criteria = prd["acceptance_criteria"]

    if feature == "reset":
        if not feedback:  # first attempt: one giant spec -> the router will send it back
            return {"specs": [{"id": "A", "key": "reset_all", "title": "Whole password-reset feature",
                               "covers_criteria": list(range(len(criteria))),
                               "acceptance_criteria": criteria, "depends_on": [], "complexity": "high",
                               "files": ["app/reset_api.py", "app/reset_tokens.py", "app/templates.py"]}]}
        covers: dict[str, list[int]] = {"A": [], "B": [], "C": []}
        for i, c in enumerate(criteria):
            covers[_bucket(c)].append(i)
        specs = []
        for sid in ("C", "B", "A"):
            if not covers[sid]:
                continue  # nothing in the PRD needs this spec
            s = dict(_RESET_SPECS[sid], id=sid, covers_criteria=covers[sid])
            s["depends_on"] = [d for d in s["depends_on"] if covers[d]]
            specs.append(s)
        return {"specs": specs}

    if feature == "pagination":
        return {"specs": [{"id": "P", "key": "pagination", "title": "Add page and limit to list_users",
                           "covers_criteria": list(range(len(criteria))), "acceptance_criteria": criteria,
                           "depends_on": [], "complexity": "medium", "files": ["app/users.py"]}]}
    if feature == "health":
        return {"specs": [{"id": "H", "key": "health", "title": "Add a health() check",
                           "covers_criteria": list(range(len(criteria))), "acceptance_criteria": criteria,
                           "depends_on": [], "complexity": "low", "files": ["app/health.py"]}]}
    return {"specs": [{"id": "X", "key": "generic", "title": prd["title"],
                       "covers_criteria": list(range(len(criteria))), "acceptance_criteria": criteria,
                       "depends_on": [], "complexity": "medium", "files": ["app/feature.py"]}]}
