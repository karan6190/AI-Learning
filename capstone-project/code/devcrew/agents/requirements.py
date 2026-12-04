"""📝 Requirements agent + 🔍 PRD critic (Class 3). Pattern: Reflection (writer <-> editor).

    write_prd()    the WRITER: request -> PRD (structured JSON, checked against a schema)
    critique_prd() the CRITIC: checklist review -> {"approved", "issues"}
                   = hard checks in CODE (facts) + the LLM's checklist review (opinion)

The mock writer "forgets" an error case on round 1 (what happens with an unknown email?),
so the class can watch the critic catch it and the writer fix it on round 2.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ValidationError, field_validator

from devcrew import llm, prompt_hub


class PRD(BaseModel):
    """🛡️ Output-schema guardrail: if code uses the PRD, it must have every section."""
    title: str
    problem: str
    goals: list[str]
    user_stories: list[str]
    acceptance_criteria: list[str]
    out_of_scope: list[str] = []
    open_questions: list[str] = []

    @field_validator("acceptance_criteria")
    @classmethod
    def at_least_one(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("a PRD needs at least one acceptance criterion")
        return v


def feature_of(text: str) -> str:
    """Which of the course's example features is this? (The mock only knows these.)"""
    t = text.lower()
    if "password" in t and "reset" in t:
        return "reset"
    if "paginat" in t or re.search(r"\bpage\b", t):
        return "pagination"
    if "health" in t:
        return "health"
    return "generic"


# ---------------------------------------------------------------------------
# The writer
# ---------------------------------------------------------------------------
def write_prd(request: str, feedback: list[str] | None = None, version: str | None = None) -> dict:
    feedback = feedback or []
    _, v = prompt_hub.get("prd_writer", version)
    prompt = prompt_hub.render("prd_writer", v, request=request, feedback="\n".join(feedback) or "(none)")
    data = llm.ask_json(prompt, mock=lambda: _mock_prd(request, feedback, v), purpose="prd_writer")
    try:
        return PRD.model_validate(data or {}).model_dump()
    except ValidationError as e:
        return {"_invalid": f"PRD failed the schema check: {e.errors()[0]['msg']}", "raw": data}


# ---------------------------------------------------------------------------
# The critic
# ---------------------------------------------------------------------------
ERROR_WORDS = r"\b(unknown|invalid|not found|wrong|not registered|past the end|over \d+)\b"
SECURITY_WORDS = r"\b(hash|hashed|secure|security|token|rate.?limit|encrypt|permission)\w*"


def hard_checks(prd: dict) -> list[str]:
    """Deterministic checks: FACTS the critic can't argue with."""
    if "_invalid" in prd:
        return [f"schema: {prd['_invalid']}"]
    issues = []
    for i, c in enumerate(prd["acceptance_criteria"]):
        if not (re.search(r"\bgiven\b", c, re.I) and re.search(r"\bthen\b", c, re.I)):
            issues.append(f"2: criterion {i} is not in Given / when / then form, so it can't become a test")
    return issues


def critique_prd(prd: dict) -> dict:
    issues = hard_checks(prd)
    if "_invalid" in prd:
        return {"approved": False, "issues": issues}
    prompt = prompt_hub.render("prd_critic", prd=prd)
    verdict = llm.ask_json(prompt, mock=lambda: _mock_critic(prd), purpose="prd_critic") or {}
    issues += [str(i) for i in verdict.get("issues", [])]
    # The decision is made by CODE: approved only if the LLM approves AND no hard check failed.
    return {"approved": bool(verdict.get("approved")) and not hard_checks(prd), "issues": issues}


def run_requirements(request: str, *, critic_on: bool = True, version: str | None = None,
                     max_rounds: int = 3, on_round=None) -> tuple[dict, int]:
    """The whole writer <-> critic loop in one call. Returns (prd, rounds)."""
    feedback: list[str] = []
    for rnd in range(1, max_rounds + 1):
        prd = write_prd(request, feedback, version)
        if not critic_on:
            if on_round:
                on_round(rnd, prd, {"approved": True, "issues": ["(critic switched off)"]})
            return prd, rnd
        verdict = critique_prd(prd)
        if on_round:
            on_round(rnd, prd, verdict)
        if verdict["approved"]:
            return prd, rnd
        feedback = verdict["issues"]
    return prd, max_rounds


# ---------------------------------------------------------------------------
# Mock answers (used when there's no API key)
# ---------------------------------------------------------------------------
def _mock_critic(prd: dict) -> dict:
    text = " ".join(prd["acceptance_criteria"]).lower()
    everything = " ".join(str(v) for v in prd.values()).lower()
    issues = []
    if not re.search(ERROR_WORDS, text):
        issues.append("3: no error cases. What happens with unknown or invalid input? "
                      "Add a Given/when/then criterion for it.")
    if re.search(r"\b(user|password|account|login)\b", everything) and not re.search(SECURITY_WORDS, everything):
        issues.append("4: users or passwords are involved but security is never mentioned.")
    return {"approved": not issues, "issues": issues}


def _mock_prd(request: str, feedback: list[str], version: str) -> dict:
    wants_errors = bool(feedback)  # any critic feedback: the (mock) writer adds the missing error cases
    feature = feature_of(request)
    friendly = version == "v2"

    if feature == "reset":
        crit = [
            "Given a registered email, when I request a password reset, then a reset token is created "
            "and an email with a reset link is sent" if not friendly else
            "Given a registered account, when I ask to reset my password, then a reset link is sent to me",
            "Given a reset token, when more than 30 minutes have passed, then the token no longer works",
            "Given a valid token, when I set a new password, then the password is stored hashed and the "
            "token cannot be used again",
            "Given the reset email, when it is rendered, then it contains the link and says it expires in 30 minutes"
            if not friendly else
            "Given the reset message, when it is shown to me, then it contains the link and says it expires in 30 minutes",
        ]
        if wants_errors:
            crit.append("Given an unknown email, when I request a reset, then I see the same message as for "
                        "a registered email (so nobody can find out which emails exist)")
        stories = ["As a user who forgot my password, I want to reset it by email, so that I can log in again"]
        if friendly:
            stories += ["As a user, I want to know how long my reset link lasts, so that I don't miss it",
                        "As a user, I want a clear message after resetting, so that I know it worked"]
        return {"title": "Password reset", "problem": "Users who forget their password are locked out.",
                "goals": ["Self-service password reset", "Reset tokens are single-use and expire after 30 minutes",
                          "Passwords are always stored hashed"],
                "user_stories": stories, "acceptance_criteria": crit,
                "out_of_scope": ["SMS reset", "Changing the email address"],
                "open_questions": ["Should we log the user out of other sessions?"] if friendly else []}

    if feature == "pagination":
        crit = ["Given page and limit, when I list users, then I get only that page of users, sorted by email",
                "Given no page or limit, when I list users, then I get all users as before"]
        if wants_errors:
            crit += ["Given a page past the end, when I list users, then I get an empty list",
                     "Given a limit over 100, when I list users, then I get a clear error"]
        return {"title": "Paginate the user list", "problem": "Listing every user at once will not scale.",
                "goals": ["page and limit parameters on list_users", "Only admins may list users (permission check unchanged)"], "user_stories":
                ["As an admin, I want to page through users, so that big lists stay fast"],
                "acceptance_criteria": crit, "out_of_scope": ["Cursor-based pagination"], "open_questions": []}

    if feature == "health":
        crit = ["Given the service is running, when I call health(), then I get {'ok': True}"]
        if wants_errors:
            crit.append("Given an unknown dependency state, when I call health(), then it still returns quickly")
        return {"title": "Health check", "problem": "Monitoring needs a way to know the service is up.",
                "goals": ["A health() function"], "user_stories":
                ["As an operator, I want a health check, so that monitoring can alert us"],
                "acceptance_criteria": crit, "out_of_scope": [], "open_questions": []}

    crit = [f"Given the new feature, when it is used as described, then it works: {request[:80]}"]
    if wants_errors:
        crit.append("Given invalid input, when the feature is used, then a clear error is returned")
    goals = [request[:80]]
    if feedback:
        goals.append("Follow the team security standard (hashing, permissions)")
    return {"title": request[:60], "problem": request, "goals": goals,
            "user_stories": [f"As a user, I want {request[:60].lower()}, so that my work is easier"],
            "acceptance_criteria": crit, "out_of_scope": [], "open_questions": ["Mock LLM: details unknown"]}
