"""CLASS 4 · Planner, complexity router & plan approval (human-in-the-loop)

    python class_04_planner.py           # you approve or reject the plan
    python class_04_planner.py --yes     # auto-approve

What you'll see:
  1. planner: PRD -> specs. The first plan is ONE giant spec; the router sends it back to split
  2. each spec gets a model by complexity (cheap model for easy work)
  3. 🛡️ plan guardrail: a silly plan is rejected
  4. 👤 LangGraph interrupt(): the graph PAUSES until a human approves the plan
  5. 📊 eval: traceability (no AI needed) + router accuracy vs human labels
"""

import argparse
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from devcrew import llm, ui
from devcrew.agents.planner import model_for, plan, route_complexity, run_planning
from devcrew.agents.requirements import run_requirements
from devcrew.guardrails.plan_guard import check_plan
from evals import eval_plan

REQUEST = "Add a password-reset feature: users enter their email, get a reset link that expires in 30 minutes, and can set a new password."


def show_plan(specs):
    ui.table(["spec", "title", "complexity", "model", "depends on", "covers PRD criteria"],
             [[s["id"], s["title"], s["complexity"], ("mock-" if llm.is_mock() else "") + model_for(s["complexity"]),
               ",".join(s["depends_on"]) or "-", ",".join(map(str, s["covers_criteria"]))] for s in specs])


class PlanState(TypedDict, total=False):
    prd: dict
    specs: list
    feedback: list
    approved: bool


def plan_node(state: PlanState):
    specs, _ = run_planning(state["prd"]) if not state.get("feedback") else (plan(state["prd"], state["feedback"]), 1)
    return {"specs": specs}


def approve_node(state: PlanState):
    decision = interrupt({"question": "Approve this plan?", "specs": state["specs"]})  # ⏸️ the graph stops here
    return {"approved": decision["approved"], "feedback": [decision["comment"]] if decision["comment"] else []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="auto-approve the plan")
    args = ap.parse_args()

    ui.banner("CLASS 4 · Planner, complexity router & plan approval")
    prd, _ = run_requirements(REQUEST)
    print(f"  input: the PRD from Class 3, '{prd['title']}', with {len(prd['acceptance_criteria'])} acceptance criteria")

    ui.section("Step 1 · Plan -> route -> (split) -> plan")

    def on_round(rnd, specs, decision, feedback):
        print(f"\n  planner round {rnd}:")
        show_plan(specs)
        print(f"  ⚖️ router: {'OK, every spec is small enough' if decision == 'ok' else feedback[0]}")

    specs, _ = run_planning(prd, on_round=on_round)
    ui.note("Big tasks fail as one prompt and succeed as small steps. Easy specs go to a small, cheap model; "
            "'high' specs are split again.")

    ui.section("Step 2 · 🛡️ Plan guardrail (devcrew/guardrails/plan_guard.py)")
    print(f"  the real plan: {check_plan(specs) or 'no problems ✅'}")
    silly = [{"id": "A", "title": "make it better", "acceptance_criteria": [], "depends_on": ["B"], "complexity": "medium"},
             {"id": "B", "title": "also this", "acceptance_criteria": ["works"], "depends_on": ["A"], "complexity": "high"},
             {"id": "C", "title": "and that", "acceptance_criteria": ["ok"], "depends_on": ["Z"], "complexity": "low"}]
    print("  a silly plan:")
    for p in check_plan(silly):
        print(f"     🛡️ {p}")

    ui.section("Step 3 · 👤 Human-in-the-loop with LangGraph interrupt()")
    g = StateGraph(PlanState)
    g.add_node("plan", plan_node)
    g.add_node("approve", approve_node)
    g.add_edge(START, "plan")
    g.add_edge("plan", "approve")
    g.add_conditional_edges("approve", lambda s: END if s["approved"] else "plan", [END, "plan"])
    app = g.compile(checkpointer=InMemorySaver())  # the checkpointer SAVES the paused state
    config = {"configurable": {"thread_id": "class4"}}

    state = app.invoke({"prd": prd}, config)
    while state.get("__interrupt__"):
        payload = state["__interrupt__"][0].value
        print("  ⏸️  graph paused. State saved. Waiting for a human...")
        show_plan(payload["specs"])
        approved, comment = ui.ask_human(payload["question"], auto=True if args.yes else None)
        state = app.invoke(Command(resume={"approved": approved, "comment": comment}), config)
        if not approved:
            print(f"  🔁 re-planning with your feedback: {comment!r}")
    print("  ▶️  plan approved, DevCrew can start coding.")
    ui.note("'Approve the plan, not just the PR.' A wrong plan caught now costs minutes; caught at PR time it "
            "wastes the whole run.")

    ui.section("Step 4 · 📊 Eval: traceability + router accuracy")
    eval_plan.show(eval_plan.run())
    ui.note("Traceability is plain counting: every PRD criterion must map to a spec. One of the most useful "
            "checks in the system, and no AI needed.")

    ui.section("Homework")
    print("  Make the router get 100%: improve _mock_complexity() in devcrew/agents/planner.py (or try a real LLM).")


if __name__ == "__main__":
    main()
