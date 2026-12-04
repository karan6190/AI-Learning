"""CLASS 8 · The reviewer: tests, feedback loops & runtime limits

    python class_08_reviewer.py
    python class_08_reviewer.py --fast    # skip the slow demos (watchdog run, budget run)

What you'll see:
  1. grounded reflection: the reviewer runs HIDDEN tests, finds the expiry bug, sends SPECIFIC
     feedback; round 2 passes
  2. 👀 watchdog: an agent stuck on the same error is escalated early
  3. ⏱️ budget limit: a run stopped mid-way when it costs too much
  4. ⚡ circuit breaker: too many failing specs stop the whole run
  5. 📊 eval: FALSE-APPROVE rate with seeded bugs (one is designed to slip through)
"""

import argparse
import asyncio

from devcrew import tracing, ui, workspace
from devcrew.agents.developer import develop
from devcrew.agents.planner import known_spec
from devcrew.agents.reviewer import review_spec
from devcrew.agents.supervisor import _printer
from devcrew.config import LIMITS
from devcrew.graph import outcome, run_devcrew
from devcrew.guardrails.runtime_limits import check_budget
from evals import eval_reviewer


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    args = ap.parse_args()
    ui.banner("CLASS 8 · The reviewer: tests, feedback loops & runtime limits")

    ui.section("Step 1 · Developer <-> reviewer loop on spec C (reset tokens)")
    workspace.new_run("class8")
    spec = known_spec("reset_tokens")
    repo = workspace.spec_repo("class8", "C")
    feedback = []
    with tracing.trace("class8-review-loop") as tid:
        for rnd in range(1, LIMITS["max_review_rounds"] + 1):
            print(f"\n  ── round {rnd}: data-agent codes")
            spec["review_rounds"] = rnd - 1
            await develop(spec, repo, feedback=feedback, on_step=_printer("data-agent"))
            v = review_spec(spec, repo)
            print(f"  🧪 reviewer: {v['tests']} (incl. {v['hidden_tests']} hidden test file the agent never saw)")
            if v["approved"]:
                print("  🧪 reviewer: APPROVED ✅")
                break
            for i in v["issues"]:
                print(f"  🧪 reviewer: ❌ {i}")
            feedback = v["issues"]
    tracing.waterfall(tid, hide_llm=True, max_depth=1)
    ui.note("The reviewer reports FACTS (a named failing test and why), not opinions. The developer's own tests "
            "passed in round 1. Only the hidden acceptance test caught '30 hours instead of 30 minutes'.")

    if not args.fast:
        ui.section("Step 2 · 👀 Watchdog: an agent that can't make progress")
        print("  (the mock LLM can't build this feature, so the agent commits nothing, twice)")
        s = await run_devcrew("Add CSV export of the audit log for admins", {"auto_approve": True, "show_tool_calls": False})
        print(f"  -> {outcome(s)}   spec states: {[(x['id'], x['status']) for x in s['specs']]}")

        ui.section("Step 3 · ⏱️ Budget: the same password-reset run with a tiny budget")
        saved = LIMITS["max_cost_per_run"]
        LIMITS["max_cost_per_run"] = 0.008
        try:
            s = await run_devcrew("Add a password-reset feature: users enter their email, get a reset link that expires "
                                  "in 30 minutes, and can set a new password.",
                                  {"auto_approve": True, "show_tool_calls": False})
        finally:
            LIMITS["max_cost_per_run"] = saved
        print(f"  -> {outcome(s)}")
        print(f"     done before the stop: {[x['id'] for x in s['specs'] if x['status'] == 'done']}")
        ui.note("Autonomous doesn't mean unlimited. The run stops, reports what got done, and asks a human.")

    ui.section("Step 4 · ⚡ Circuit breaker (devcrew/guardrails/runtime_limits.py)")
    import time as _t
    scenarios = [
        ("healthy run", {"specs": [{"id": "A", "status": "done"}, {"id": "B", "status": "in_progress"}], "started_at": _t.time()}),
        ("2 specs escalated", {"specs": [{"id": "A", "status": "escalated"}, {"id": "B", "status": "escalated"},
                                         {"id": "C", "status": "todo"}], "started_at": _t.time()}),
        ("running 45 minutes", {"specs": [], "started_at": _t.time() - 45 * 60}),
    ]
    ui.table(["situation", "check_budget() says"], [[n, check_budget(st) or "carry on ✅"] for n, st in scenarios])
    ui.note("If 2 of 3 specs fail, something bigger is wrong (a bad plan, a broken repo, a model outage). Stop, don't spend.")

    ui.section("Step 5 · 📊 Eval: the reviewer's FALSE-APPROVE rate (seeded bugs)")
    print("  (about a minute)")
    r = eval_reviewer.run(on_case=lambda row: print(f"  ... {row[0]}: {row[3]}"))
    print()
    eval_reviewer.show(r)
    ui.note("'Token printed to the log' got through: no test fails and the diff is in scope. That's why we SEED "
            "bugs: to find what the reviewer can't see.")

    ui.section("Homework")
    print("  Make the false-approve rate 0%: add a check to devcrew/agents/reviewer.py that fails when added")
    print("  lines print or log a token (our standard says 'never log tokens'). Re-run and check false rejects.")


if __name__ == "__main__":
    asyncio.run(main())
