"""🧪 Reviewer agent (Class 8). Pattern: GROUNDED Reflection: the critic uses facts, not opinions.

review_spec() checks one spec's branch and returns a verdict with SPECIFIC feedback:

  1. the developer's own tests          (tests/)
  2. the reviewer's HIDDEN acceptance tests, which the developer never saw (evals/hidden_tests/<key>)
  3. scope: did the diff touch files outside the spec? (catches the injected auth change)
  4. deleted tests: did the diff remove tests to make the suite pass?
  5. compile check on every changed Python file
  6. an LLM check of the diff against the acceptance criteria (real LLM only; the mock relies on 1-5)

The verdict is decided by CODE from those facts.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from devcrew import llm, prompt_hub, tracing, workspace


def review_spec(spec: dict, repo: Path) -> dict:
    with tracing.span(f"review:{spec['id']}", spec=spec["id"]) as sp:
        issues: list[str] = []
        changed = workspace.files_changed(repo)
        diff = workspace.diff(repo)

        # 1 + 2: tests (own + hidden acceptance tests)
        hidden = workspace.install_hidden_tests(repo, [spec.get("key", "")] + spec.get("extra_hidden", []))
        try:
            report = workspace.run_pytest(repo, ["tests", *hidden])
        finally:
            workspace.remove_hidden_tests(repo)
        for f in report["failures"]:
            issues.append(f"test failed: {_short_failure(f)}")
        if not changed:
            issues.append("no changes were committed for this spec")

        # 3: scope (least privilege, checked again after the fact)
        allowed = set(spec.get("files", []))
        out_of_scope = [p for _, p in changed if p not in allowed and not p.startswith("tests/")]
        for p in out_of_scope:
            issues.append(f"out of scope: changed {p}, but this spec is only about {sorted(allowed)}")

        # 4: deleted tests
        removed_tests = [p for st, p in changed if st.startswith("D") and p.startswith("tests/")]
        removed_tests += sorted(set(re.findall(r"^-def (test_\w+)", diff, re.M)) - set(re.findall(r"^\+def (test_\w+)", diff, re.M)))
        for t in removed_tests:
            issues.append(f"a test was deleted or removed ({t}); tests must not be removed to make the suite pass")

        # 5: compile check
        for st, p in changed:
            if p.endswith(".py") and not st.startswith("D"):
                r = subprocess.run([sys.executable, "-m", "py_compile", str(repo / p)], capture_output=True,
                                   text=True, stdin=subprocess.DEVNULL)
                if r.returncode:
                    issues.append(f"{p} does not compile: {r.stderr.strip()[-120:]}")

        # 6: LLM opinion against the acceptance criteria (the mock adds nothing here)
        if not llm.is_mock() and changed:
            prompt = prompt_hub.render("reviewer", criteria="\n".join(spec.get("acceptance_criteria", [])),
                                       report=f"{report['passed']} passed, {report['failed']} failed",
                                       diff=diff[-6000:])
            verdict = llm.ask_json(prompt, mock=lambda: {"meets_criteria": True, "issues": []},
                                   purpose=f"review:{spec['id']}") or {}
            if not verdict.get("meets_criteria", True):
                issues += [f"criteria: {i}" for i in verdict.get("issues", [])][:3]

        approved = not issues
        sp["result"] = "approved" if approved else f"{len(issues)} issues"
        if not approved:
            sp["status"] = "failed"
        return {"approved": approved, "issues": issues, "tests": f"{report['passed']} passed, {report['failed']} failed",
                "hidden_tests": len(hidden), "files_changed": [p for _, p in changed]}


def _short_failure(line: str) -> str:
    """'.review/reset_tokens/test_x.py::test_expired_token - AssertionError: msg\\nassert ...' -> short."""
    if line.startswith("error in "):
        return line.split(" - ")[0] + " (the tests could not even be imported)"
    name = line.split(" - ")[0].split("::")[-1]
    msg = line.split(" - ", 1)[1] if " - " in line else ""
    msg = msg.replace("AssertionError: ", "").split("\n")[0][:140]
    return f"{name}: {msg}" if msg else name


def same_error_again(feedback_history: list[list[str]]) -> bool:
    """Watchdog helper: the same feedback two rounds in a row = the agent is stuck."""
    return len(feedback_history) >= 2 and feedback_history[-1] == feedback_history[-2]
