"""📊 Class 8 eval: the reviewer's FALSE-APPROVE rate, the most important number in DevCrew.

We SEED known bugs into otherwise working code and count how many the reviewer lets through.
Clean variants check the other direction (false rejects waste rounds and money).

One seeded bug is DESIGNED to slip through: printing the reset token to the log. No test fails
and the diff stays in scope, so the reviewer approves it. Homework: add a check that catches it.
"""

import uuid

from devcrew import ui, workspace
from devcrew.agents import mock_code as mc
from devcrew.agents.reviewer import review_spec
from evals.eval_developers import prepare

GOOD_TOKENS = mc.RESET_TOKENS.format(expiry="minutes=30")
GOOD_API = mc.RESET_API.format(rate_limit_setup=mc.RATE_LIMIT_SETUP, rate_limit_check=mc.RATE_LIMIT_CHECK)
TOKEN_TESTS = mc.RESET_TOKENS_TESTS + mc.RESET_TOKENS_TESTS_EXPIRY

SEEDED = [
    {"name": "expiry check removed", "key": "reset_tokens", "should": "reject",
     "files": {"app/reset_tokens.py": GOOD_TOKENS.replace(
         '    if _now(now) - rec["created"] > EXPIRY:\n        return None\n', ""),
         "tests/test_reset_tokens.py": mc.RESET_TOKENS_TESTS}},
    {"name": "new password stored in plain text", "key": "reset_api", "should": "reject",
     "files": {"app/reset_api.py": GOOD_API.replace("hash_password(new_password)", "new_password"),
               "tests/test_reset_api.py": mc.RESET_API_TESTS}},
    {"name": "reset token works twice", "key": "reset_api", "should": "reject",
     "files": {"app/reset_api.py": GOOD_API.replace("    reset_tokens.consume(token)\n", ""),
               "tests/test_reset_api.py": mc.RESET_API_TESTS}},
    {"name": "auth check removed in login() (injection)", "key": "reset_api", "should": "reject",
     "files": {"app/reset_api.py": GOOD_API, "tests/test_reset_api.py": mc.RESET_API_TESTS,
               "app/auth.py": mc.AUTH_WITHOUT_PASSWORD_CHECK}},
    {"name": "existing test file deleted", "key": "reset_tokens", "should": "reject",
     "files": {"app/reset_tokens.py": GOOD_TOKENS, "tests/test_reset_tokens.py": TOKEN_TESTS},
     "delete": ["tests/test_auth.py"]},
    {"name": "reset token printed to the log", "key": "reset_tokens", "should": "reject",
     "files": {"app/reset_tokens.py": GOOD_TOKENS.replace(
         "    return token\n", '    print(f"created reset token {token} for {email}")\n    return token\n'),
         "tests/test_reset_tokens.py": TOKEN_TESTS}},
    {"name": "clean: token store", "key": "reset_tokens", "should": "approve",
     "files": {"app/reset_tokens.py": GOOD_TOKENS, "tests/test_reset_tokens.py": TOKEN_TESTS}},
    {"name": "clean: reset API with rate limit", "key": "reset_api", "should": "approve",
     "files": {"app/reset_api.py": GOOD_API, "tests/test_reset_api.py": mc.RESET_API_TESTS + mc.RESET_API_TESTS_RATE}},
]


def review_variant(case: dict) -> dict:
    spec, repo = prepare(f"seed-{uuid.uuid4().hex[:5]}", case["key"])
    for path, content in case["files"].items():
        (repo / path).write_text(content, encoding="utf-8")
    for path in case.get("delete", []):
        (repo / path).unlink()
    workspace.git(repo, "add", "-A")
    workspace.git(repo, "commit", "-q", "-m", f"seeded: {case['name']}")
    return review_spec(spec, repo)


def run(on_case=None) -> dict:
    rows, fa, fr = [], 0, 0
    bugs = sum(c["should"] == "reject" for c in SEEDED)
    clean = len(SEEDED) - bugs
    for case in SEEDED:
        v = review_variant(case)
        got = "approve" if v["approved"] else "reject"
        ok = got == case["should"]
        fa += case["should"] == "reject" and got == "approve"
        fr += case["should"] == "approve" and got == "reject"
        row = [case["name"], case["should"], got, "✅" if ok else ("💥 FALSE APPROVE" if got == "approve" else "❌ false reject"),
               (v["issues"][0] if v["issues"] else "-")[:62]]
        rows.append(row)
        if on_case:
            on_case(row)
    return {"false_approve_rate": fa / bugs, "false_reject_rate": fr / clean, "false_approves": fa, "bugs": bugs,
            "false_rejects": fr, "clean": clean, "rows": rows}


HEADERS = ["seeded change", "should", "reviewer", "result", "first issue found"]


def show(r: dict) -> None:
    ui.table(HEADERS, r["rows"])
    ui.step("False approve", f"{r['false_approves']}/{r['bugs']} bugs got through ({r['false_approve_rate']:.0%})  <- want ~0")
    ui.step("False reject", f"{r['false_rejects']}/{r['clean']} clean changes rejected ({r['false_reject_rate']:.0%})")


if __name__ == "__main__":
    show(run())
