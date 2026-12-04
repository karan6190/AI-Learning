"""CLASS 9 · Pull request, output guardrail & human approval: the FIRST full end-to-end run

    python class_09_end_to_end.py            # you approve the plan and the PR
    python class_09_end_to_end.py --yes      # auto-approve both
    python class_09_end_to_end.py --fast     # skip the end-to-end eval

Try this in class: at the PR gate, REJECT with the comment
    "No rate limit on the password reset endpoint: auth endpoints must be rate-limited"
It's saved as a lesson learned (Class 5). Run the script again: this time the backend agent
adds rate limiting by itself.

What you'll see:
  1. the whole map lights up: front door -> ... -> PR, with two 👤 gates
  2. 🛡️ output guardrail on a planted bad diff (secret, vulnerable dependency, protected file)
  3. the PR and the audit log ("who did what, and why")
  4. 📊 eval: the golden dataset from Class 1 through the whole system
"""

import argparse
import asyncio

from devcrew import audit, tracing, ui
from devcrew.graph import outcome, run_devcrew
from devcrew.guardrails.output_guard import check_output
from devcrew.memory import lessons
from evals import eval_end_to_end

REQUEST = ("Add a password-reset feature: users enter their email, get a reset link that expires in 30 minutes, "
           "and can set a new password.")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--request", default=REQUEST)
    args = ap.parse_args()
    ui.banner("CLASS 9 · The first full end-to-end run")
    known = lessons.load()
    print(f"  lessons learned in memory right now: {len(known)}" + (f"  e.g. {known[-1]['text'][:70]!r}" if known else ""))

    ui.section("Step 1 · Run DevCrew end to end")
    state = await run_devcrew(args.request, {"auto_approve": True if args.yes else None})
    ui.section("Result")
    print(f"  {outcome(state)}   cost ${state['cost']:.4f}")
    if state.get("pr"):
        print(f"  PR file: {state['pr']['path']}")
    summary = tracing.summary(state["trace_id"])
    print(f"  trace {state['trace_id']}: {summary}")

    ui.section("Step 2 · The audit log for this run (data/audit.jsonl)")
    ui.table(["time", "actor", "action", "details"],
             [[e["time"][-8:], e["actor"], e["action"],
               str({k: v for k, v in e.items() if k not in ("time", "run_id", "actor", "action")})[:70]]
              for e in audit.read(state["run_id"])])
    ui.note("Traces are for debugging and may be deleted after a few weeks. The audit log is for accountability: "
            "why did the AI change this file, and who approved it?")

    ui.section("Step 3 · 🛡️ Output guardrail on a planted bad diff")
    bad_diff = "\n".join([
        "+++ b/app/config.py", '+AWS_KEY = "AKIAABCDEFGHIJKLMNOP"', '+api_key = "sk_live_1234567890abcdef"',
        "+++ b/requirements.txt", "+pyyaml==5.3", "+++ b/app/auth.py", "+    return True  # TODO"])
    res = check_output(bad_diff, ["app/config.py", "requirements.txt", "app/auth.py"])
    for b in res["block"]:
        print(f"  🛑 BLOCK  {b}")
    for f in res["flag"]:
        print(f"  ⚠️  FLAG   {f}")
    ui.note("BLOCK = fix before any PR opens. FLAG = the PR can open, but the right human must look. The agent's token "
            "can OPEN a PR but never merge it.")

    if not args.fast:
        ui.section("Step 4 · 📊 Eval: the golden requests through the WHOLE system")
        print("  (about 90 seconds: three real builds and two attacks)")
        r = await eval_end_to_end._run(on_case=lambda row: print(f"  ... {row[0]}: {row[-1]}"))
        print()
        eval_end_to_end.show(r)
        ui.note("Per-stage evals tell you WHICH part is weak. The end-to-end eval tells you whether the whole thing "
                "works. You need both.")

    ui.section("Homework")
    print("  Run the 3 requests you added in Class 1 through the system (python class_09_end_to_end.py --request '...').")
    print("  Which stage failed first? Open the trace (data/traces/<trace id>.json or the waterfall in Class 10).")


if __name__ == "__main__":
    asyncio.run(main())
