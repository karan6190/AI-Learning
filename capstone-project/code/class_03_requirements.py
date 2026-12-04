"""CLASS 3 · Requirements agent + Reflection (writer <-> critic)

    python class_03_requirements.py
    python class_03_requirements.py --request "Add pagination to the user list"
    python class_03_requirements.py --push-prompts     # optional: upload prompts to LangSmith Prompt Hub

What you'll see:
  1. the prompt comes from the (local) Prompt Hub, with versions
  2. the reflection loop: draft -> critic finds a gap -> writer fixes it
  3. 🛡️ structured output: a PRD missing sections is rejected by the schema
  4. 📊 eval: LLM-as-judge, critic OFF vs ON. Is reflection worth the extra calls?
"""

import argparse

from devcrew import llm, prompt_hub, tracing, ui
from devcrew.agents.requirements import PRD, run_requirements
from evals import eval_prd

DEFAULT = "Add a password-reset feature: users enter their email, get a reset link that expires in 30 minutes, and can set a new password."


def show_round(rnd, prd, verdict):
    ui.section(f"Round {rnd}: writer -> critic")
    if "_invalid" in prd:
        print(f"  ❌ {prd['_invalid']}")
    else:
        print(f"  📝 {prd['title']}  ({len(prd['acceptance_criteria'])} acceptance criteria)")
        for i, c in enumerate(prd["acceptance_criteria"]):
            print(f"     {i}. {c}")
    for issue in verdict["issues"]:
        print(f"  🔍 critic: {issue}")
    print(f"  🔍 verdict: {'APPROVED ✅' if verdict['approved'] else 'send back to the writer 🔁'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--request", default=DEFAULT)
    ap.add_argument("--push-prompts", action="store_true")
    args = ap.parse_args()

    ui.banner("CLASS 3 · Requirements agent + Reflection")
    if args.push_prompts:
        for line in prompt_hub.push_to_langsmith():
            print("  " + line)

    ui.section("Step 1 · The prompt lives in the Prompt Hub, not in the code")
    for name in ["prd_writer", "prd_critic"]:
        print(f"  {name:<11} versions: {prompt_hub.versions(name)}   in use: {prompt_hub.get(name)[1]}")
    text, v = prompt_hub.get("prd_writer")
    ui.box(f"devcrew/prompts/prd_writer/{v}.txt (first lines)", "\n".join(text.splitlines()[:7]))
    ui.note("Notice the request goes inside a labelled block: it's DATA to describe, not orders to follow.")

    ui.section("Step 2 · The reflection loop")
    print(f"  request: {args.request}")
    with tracing.trace("class3-requirements") as tid:
        prd, rounds = run_requirements(args.request, on_round=show_round)
    print(f"\n  Finished after {rounds} round(s).")
    tracing.waterfall(tid)
    ui.note("The critic works from a CHECKLIST, so its feedback is specific ('no error cases: what happens with an "
            "unknown email?'). Code makes the final call: approved only if no hard check failed.")

    ui.section("Step 3 · 🛡️ Structured output: the schema is a guardrail")
    try:
        PRD.model_validate({"title": "x", "problem": "y", "goals": [], "user_stories": [], "acceptance_criteria": []})
    except Exception as e:
        print(f"  a PRD with no acceptance criteria -> rejected: {e.errors()[0]['msg']}")
    ui.note("If code uses the LLM's output, force it into a schema and reject anything that doesn't fit. "
            "No criteria = no tests = no way to know we're done.")

    ui.section("Step 4 · 📊 Eval: LLM-as-judge, critic OFF vs ON (evals/datasets/prd_golden.json)")
    off = eval_prd.run(critic_on=False)
    on = eval_prd.run(critic_on=True)
    eval_prd.show(off, "critic OFF (writer only)")
    eval_prd.show(on, "critic ON (writer + critic)")
    print()
    ui.table(["experiment", "avg score", "LLM calls", "cost"], [
        ["writer only", f"{off['score']:.2f}", off["llm_calls"], f"${off['cost']:.4f}"],
        ["writer + critic", f"{on['score']:.2f}", on["llm_calls"], f"${on['cost']:.4f}"]])
    ui.note("Reflection is not free: it roughly doubles the calls. The eval tells us whether the quality gain is "
            "worth it. (Costs are illustrative; see devcrew/llm.py.)")
    print(f"\n  session total: {llm.STATS['calls']} LLM calls, ~{llm.STATS['tokens']} tokens")

    ui.section("Homework")
    print("  Add a 6th item to devcrew/prompts/prd_critic/v1.txt (save it as v2.txt), re-run, compare scores.")


if __name__ == "__main__":
    main()
