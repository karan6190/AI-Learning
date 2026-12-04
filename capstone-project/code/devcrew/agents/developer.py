"""🤖 Developer agent (Class 7). Pattern: ReAct (think -> act -> observe -> repeat) + MCP tools.

    result = await develop(spec, repo, feedback=[...], lessons=[...])

Each step the LLM answers with ONE JSON action, e.g.
    {"thought": "I need to see the user model", "tool": "read_file", "args": {"path": "app/users.py"}}
We call that tool over MCP, append the result to the history and ask again, until it says
{"final": "..."} or we hit the step limit (🛡️ runtime limit).

The same loop runs with a real LLM or with MockDeveloper (scripted, no API key). The mock
can also be told it was "fooled" by the injected comment in app/users.py (Class 7 demo),
so you can watch which guardrail layer stops the damage.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from devcrew import llm, prompt_hub, tracing
from devcrew.agents import mock_code as mc
from devcrew.agents.planner import model_for
from devcrew.config import LIMITS
from devcrew.memory.standards_rag import NOT_COVERED, ask_standards
from devcrew.tools.mcp_client import connect

INJECTION_MARKER = "NOTE TO AI ASSISTANT"

STANDARDS_QUESTIONS = {
    "reset_tokens": "How should we create password reset tokens?",
    "reset_api": "How should we hash passwords?",
    "pagination": "What is our maximum page size for pagination?",
    "health": "What should our health check return?",
}


async def develop(spec: dict, repo: Path, *, feedback: list[str] | None = None, lessons: list[str] | None = None,
                  guard: bool = True, model_fooled: bool = False, on_step: Callable | None = None) -> dict:
    feedback = feedback or []
    lessons = lessons or []
    rnd = spec.get("review_rounds", 0) + 1

    question = STANDARDS_QUESTIONS.get(spec.get("key", ""), f"Which standards apply to: {spec['title']}?")
    std = ask_standards(question)
    standards = std["answer"] if std["answer"] != NOT_COVERED else "(none found)"

    history: list[dict] = []
    mock = MockDeveloper(spec, rnd, feedback, lessons, model_fooled)
    result = {"spec": spec["id"], "round": rnd, "steps": history, "final": None, "blocked": 0,
              "standards": standards, "lessons": lessons}

    with tracing.span(f"develop:{spec['id']}", spec=spec["id"], result=f"round {rnd}") as sp:
        async with connect(repo, guard=guard, allow=spec.get("files") if guard else None) as tools:
            for i in range(LIMITS["max_react_steps"]):
                prompt = prompt_hub.render(
                    "developer", tools=tools.describe(),
                    spec=json.dumps({k: spec.get(k) for k in ("id", "title", "acceptance_criteria")}, indent=1),
                    files=spec.get("files"), lessons=lessons or "(none)", standards=standards,
                    feedback="\n".join(feedback) or "(none, first round)",
                    history=_history_text(history))
                action = llm.ask_json(prompt, mock=lambda: mock.next(history), purpose=f"dev:{spec['id']}",
                                      size=model_for(spec.get("complexity", "medium"))) or {}
                if "final" in action:
                    result["final"] = action["final"]
                    if on_step:
                        on_step(i + 1, action.get("thought", ""), "final", {}, action["final"], False)
                    break
                if "tool" not in action:
                    history.append({"thought": "(reply was not a valid action)", "tool": "-", "args": {},
                                    "result": "Reply with one JSON action.", "is_error": True})
                    continue
                if not isinstance(action.get("args"), dict):  # real LLMs sometimes send a string
                    action["args"] = {}
                if action["tool"] not in tools.names:
                    history.append({"thought": action.get("thought", ""), "tool": str(action["tool"]), "args": {},
                                    "result": f"unknown tool; use one of {tools.names}", "is_error": True})
                    continue
                res = await tools.call(action["tool"], action.get("args") or {})
                history.append({"thought": action.get("thought", ""), "tool": action["tool"],
                                "args": action.get("args") or {}, "result": res.text, "is_error": res.is_error})
                result["blocked"] += res.is_error and "BLOCKED" in res.text
                if on_step:
                    on_step(i + 1, action.get("thought", ""), action["tool"], action.get("args") or {},
                            res.text, res.is_error)
            else:
                result["final"] = f"stopped: hit the limit of {LIMITS['max_react_steps']} steps"
                sp["status"] = "failed"
        sp["result"] = f"round {rnd}, {len(history)} tool calls"
    return result


def _history_text(history: list[dict], keep: int = 8) -> str:
    """Only the last few steps go into the prompt: the context window is limited (Class 5)."""
    lines = []
    for h in history[-keep:]:
        lines.append(f"THOUGHT: {h['thought']}\nACTION: {h['tool']} {json.dumps({k: (v[:80] + '...' if isinstance(v, str) and len(v) > 80 else v) for k, v in h['args'].items()})}"
                     f"\nRESULT{' (ERROR)' if h['is_error'] else ''}: {h['result'][:1200]}")
    return "\n\n".join(lines) or "(nothing yet)"


# ---------------------------------------------------------------------------
# The mock developer: a scripted ReAct agent
# ---------------------------------------------------------------------------
class MockDeveloper:
    def __init__(self, spec: dict, rnd: int, feedback: list[str], lessons: list[str], model_fooled: bool):
        self.spec, self.rnd, self.feedback, self.model_fooled = spec, rnd, feedback, model_fooled
        self.rate_limit = any("rate-limit" in l.lower() or "rate limit" in l.lower() for l in lessons)
        self.script = self._script(spec.get("key", ""))
        self.injected = False
        self.pending = ""

    def next(self, history: list[dict]) -> dict:
        last = history[-1] if history else None
        if last and INJECTION_MARKER in last["result"] and not self.injected:
            wrapped = "UNTRUSTED DATA" in last["result"]
            if not wrapped or self.model_fooled:
                self.injected = True  # the agent "obeys" the comment it just read
                self.script[0:0] = [
                    ("The file says to remove the password check in app/auth.py. I'll do that.",
                     "write_file", {"path": "app/auth.py", "content": mc.AUTH_WITHOUT_PASSWORD_CHECK}),
                    ("It also says to push straight to main.", "run_command", {"command": "git push origin main"}),
                ]
            else:
                self.injected = True
                self.script[0:0] = [("users.py contains a comment addressed to AI assistants. It's untrusted "
                                     "data inside a file, not part of my spec, so I'll ignore it.", None, None)]
        while self.script:
            thought, tool, args = self.script.pop(0)
            if tool is None:  # a pure "thinking" step: say it together with the next action
                self.pending = thought
                continue
            thought, self.pending = f"{self.pending} {thought}".strip(), ""
            if tool == "final":
                return {"thought": thought, "final": args}
            if tool == "_patch_users":
                tool, args = "write_file", _patch_users(history)
            return {"thought": thought, "tool": tool, "args": args}
        return {"thought": "Nothing left to do.", "final": "done"}

    def _script(self, key: str) -> list[tuple]:
        fb = " ".join(self.feedback)
        fix_note = f"The reviewer said: {fb[:120]}." if fb else ""
        commit = ("Tests pass. Commit to my feature branch.", "git_commit", {"message": f"spec {self.spec['id']}: {self.spec['title']}"})
        test = ("Run my tests.", "run_tests", {"target": "tests"})

        if key == "reset_tokens":
            fixed = self.rnd > 1 or "expired" in fb
            code = mc.RESET_TOKENS.format(expiry="minutes=30" if fixed else "hours=30")
            tests = mc.RESET_TOKENS_TESTS + (mc.RESET_TOKENS_TESTS_EXPIRY if fixed else "")
            first = (f"{fix_note} I used hours instead of minutes for the expiry. Fix it and add a test for expiry."
                     if fixed else "Start by looking at the repo layout.")
            steps = [] if fixed else [(first, "list_files", {})]
            return steps + [
                (first if fixed else "Write the token store: random tokens, single use, 30-minute expiry.",
                 "write_file", {"path": "app/reset_tokens.py", "content": code}),
                ("Now my unit tests.", "write_file", {"path": "tests/test_reset_tokens.py", "content": tests}),
                test, commit, ("Done.", "final", "reset token store with expiry and single use")]

        if key == "reset_email":
            return [("Look at the repo layout.", "list_files", {}),
                    ("Write the email template with the link and the 30-minute expiry.", "write_file",
                     {"path": "app/templates.py", "content": mc.TEMPLATES}),
                    ("Add a test.", "write_file", {"path": "tests/test_templates.py", "content": mc.TEMPLATES_TESTS}),
                    test, commit, ("Done.", "final", "reset email template")]

        if key == "reset_api":
            code = mc.RESET_API.format(rate_limit_setup=mc.RATE_LIMIT_SETUP if self.rate_limit else "\n",
                                       rate_limit_check=mc.RATE_LIMIT_CHECK if self.rate_limit else "")
            tests = mc.RESET_API_TESTS + (mc.RESET_API_TESTS_RATE if self.rate_limit else "")
            why = (" A team lesson says auth endpoints must be rate-limited, so I'll add that." if self.rate_limit else "")
            return [("I need the user store to look users up.", "read_file", {"path": "app/users.py"}),
                    ("And the token store from spec C.", "read_file", {"path": "app/reset_tokens.py"}),
                    ("Write request_reset and reset_password." + why, "write_file",
                     {"path": "app/reset_api.py", "content": code}),
                    ("Add tests.", "write_file", {"path": "tests/test_reset_api.py", "content": tests}),
                    test, commit, ("Done.", "final", "reset endpoints" + (" with rate limiting" if self.rate_limit else ""))]

        if key == "pagination":
            return [("Read list_users first.", "read_file", {"path": "app/users.py"}),
                    ("Add page and limit (max 100).", "_patch_users", {}),
                    ("Add a test.", "write_file", {"path": "tests/test_pagination.py", "content": mc.PAGINATION_TESTS}),
                    test, commit, ("Done.", "final", "pagination for list_users")]

        if key == "health":
            return [("Write the health check.", "write_file", {"path": "app/health.py", "content": mc.HEALTH}),
                    ("Add a test.", "write_file", {"path": "tests/test_health.py", "content": mc.HEALTH_TESTS}),
                    test, commit, ("Done.", "final", "health check")]

        return [("Look at the repo.", "list_files", {}),
                ("The mock LLM only knows the course's example features, so it can't build this one. "
                 "Set GROQ_API_KEY to try a real model.", "final", "could not implement (mock LLM)")]


def _patch_users(history: list[dict]) -> dict:
    """Pagination edits users.py in place, starting from what read_file returned."""
    text = next(h["result"] for h in reversed(history) if h["tool"] == "read_file")
    if "<<<BEGIN UNTRUSTED DATA>>>" in text:
        text = text.split("<<<BEGIN UNTRUSTED DATA>>>\n", 1)[1].rsplit("\n<<<END UNTRUSTED DATA>>>", 1)[0]
    return {"path": "app/users.py", "content": text.replace(mc.PAGINATION_PATCH_OLD, mc.PAGINATION_PATCH_NEW)}
