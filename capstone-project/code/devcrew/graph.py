"""The whole DevCrew pipeline as ONE LangGraph (Class 9 runs it end to end).

 input_guard ─► requirements ⇄ prd_critic ─► planner ⇄ (router) ─► plan_guard ─► 👤 approve_plan
      │                                                                              │
      ▼ blocked                                                                      ▼
     END            ┌────────────── reviewer ◄── develop ×N (parallel, A2A + MCP) ◄─ supervisor ◄─┐
                    │                                                                          │
                    └──────────────────────────────────────────────────────────────────────────┘
                    supervisor (all done) ─► integrate ─► output_guard ─► open_pr ─► 👤 approve_pr ─► END

Each class builds and runs one part of this on its own; this file joins them.
Use run_devcrew(request, settings) to run it; it handles the human-in-the-loop pauses.
"""

from __future__ import annotations

import time
import uuid

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt

from devcrew import audit, llm, tracing, ui, workspace
from devcrew.agents import integrator, planner, requirements, reviewer, supervisor
from devcrew.config import LIMITS
from devcrew.guardrails.input_guard import check_input
from devcrew.guardrails.plan_guard import check_plan
from devcrew.guardrails.runtime_limits import check_budget, run_cost
from devcrew.memory.lessons import save_lesson
from devcrew.state import DevCrewState

DEFAULT_SETTINGS = {"auto_approve": None, "critic_on": True, "prompt_version": None, "guardrails_on": True,
                    "use_memory": True, "dry_run": False, "verbose": True, "show_tool_calls": True}


def say(state: dict, text: str) -> None:
    if state.get("settings", {}).get("verbose", True):
        print(text)


# ---------------------------------------------------------------------------
# ① Intake & requirements (Classes 2-3)
# ---------------------------------------------------------------------------
async def input_guard_node(state: DevCrewState):
    with tracing.span("input_guard") as sp:
        res = check_input(state["request"])
        if res.blocked:
            sp["status"] = "blocked"
            sp["reason"] = res.reason
            audit.write(state["run_id"], "input_guard", "blocked", reason=res.reason)
            say(state, f"  🛡️ INPUT GUARDRAIL blocked the request: {res.reason}")
            return {"blocked_reason": res.reason}
    if res.redactions:
        say(state, f"  🛡️ input guardrail redacted: {res.redactions}")
    say(state, "  🚪 front door: request accepted")
    return {"request": res.clean_text, "blocked_reason": None, "started_at": time.time(),
            "cost_start": llm.STATS["cost"], "prd_rounds": 0, "plan_rounds": 0, "prd_feedback": [],
            "plan_feedback": []}


async def requirements_node(state: DevCrewState):
    with tracing.span("requirements", round=state.get("prd_rounds", 0) + 1):
        prd = requirements.write_prd(state["request"], state.get("prd_feedback"),
                                     state["settings"].get("prompt_version"))
    n = state.get("prd_rounds", 0) + 1
    say(state, f"  📝 requirements agent: PRD round {n} with {len(prd.get('acceptance_criteria', []))} acceptance criteria")
    return {"prd": prd, "prd_rounds": n}


async def prd_critic_node(state: DevCrewState):
    if not state["settings"].get("critic_on", True):
        return {"prd_ok": "_invalid" not in state["prd"], "prd_feedback": []}
    with tracing.span("prd_critic") as sp:
        verdict = requirements.critique_prd(state["prd"])
        sp["result"] = "approved" if verdict["approved"] else f"{len(verdict['issues'])} issues"
    for i in verdict["issues"]:
        say(state, f"     🔍 critic: {i}")
    if verdict["approved"]:
        say(state, "     🔍 critic: approved")
    return {"prd_ok": verdict["approved"], "prd_feedback": verdict["issues"]}


def after_critic(state: DevCrewState):
    if state.get("prd_ok") or state.get("prd_rounds", 0) >= LIMITS["max_prd_rounds"]:
        return "planner" if "_invalid" not in state["prd"] else "report"
    return "requirements"


# ---------------------------------------------------------------------------
# ② Planning (Class 4)
# ---------------------------------------------------------------------------
async def planner_node(state: DevCrewState):
    with tracing.span("planner", round=state.get("plan_rounds", 0) + 1) as sp:
        specs = planner.plan(state["prd"], state.get("plan_feedback"))
        sp["result"] = f"{len(specs)} specs"
    say(state, f"  🧭 planner: {len(specs)} spec(s): " + ", ".join(f"{s['id']} [{s['complexity']}] {s['title']}" for s in specs))
    return {"specs": [{"id": "__reset__"}] + specs, "plan_rounds": state.get("plan_rounds", 0) + 1}


def after_planner(state: DevCrewState):
    decision, feedback = planner.route_complexity(state["specs"])
    if decision == "split" and state.get("plan_rounds", 0) < LIMITS["max_plan_rounds"]:
        return "split"
    return "plan_guard"


async def split_node(state: DevCrewState):
    _, feedback = planner.route_complexity(state["specs"])
    say(state, f"  ⚖️ router: {feedback[0]}")
    return {"plan_feedback": feedback}


async def plan_guard_node(state: DevCrewState):
    with tracing.span("plan_guard") as sp:
        problems = check_plan(state["specs"])
        if problems:
            sp["status"] = "blocked"
            sp["reason"] = problems[0]
    if problems:
        say(state, f"  🛡️ PLAN GUARDRAIL: {problems}")
        return {"plan_problems": problems, "blocked_reason": "plan rejected: " + "; ".join(problems)}
    for s in state["specs"]:
        s_model = llm.MODELS[planner.model_for(s["complexity"])] if not llm.is_mock() else f"mock-{planner.model_for(s['complexity'])}"
        say(state, f"     spec {s['id']}: {s['title']}  (complexity {s['complexity']} -> {s_model}, depends on {s['depends_on'] or '-'})")
    return {"plan_problems": []}


async def approve_plan_node(state: DevCrewState):
    auto = state["settings"].get("auto_approve")
    payload = {"gate": "plan", "question": "Approve this plan?",
               "specs": [{k: s.get(k) for k in ("id", "title", "complexity", "depends_on", "covers_criteria")}
                         for s in state["specs"]]}
    decision = {"approved": auto, "comment": ""} if auto is not None else interrupt(payload)
    audit.write(state["run_id"], "human", "plan " + ("approved" if decision["approved"] else "rejected"),
                comment=decision.get("comment", ""))
    if decision["approved"]:
        return {"plan_approved": True}
    return {"plan_approved": False, "plan_feedback": [f"human: {decision.get('comment', '')}"]}


# ---------------------------------------------------------------------------
# ③-⑤ Supervisor, parallel developers, reviewer (Classes 6-8)
# ---------------------------------------------------------------------------
_REGISTRY: supervisor.Registry | None = None


async def get_registry() -> supervisor.Registry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = await supervisor.start_agents()
    return _REGISTRY


async def supervisor_node(state: DevCrewState):
    supervisor.STEP_PRINTER["on"] = state["settings"].get("show_tool_calls", True) and state["settings"].get("verbose", True)
    stop = check_budget(state)
    if stop:
        say(state, f"  ⏱️ RUNTIME LIMIT: {stop}")
        audit.write(state["run_id"], "orchestrator", "stopped", reason=stop)
        return {"stop_reason": stop}
    registry = await get_registry()
    workspace.ensure_run(state["run_id"])
    log: list = []
    with tracing.span("supervisor"):
        updates = supervisor.assign(state["specs"], registry, log)
    for row in log:
        say(state, f"  🎯 supervisor: spec {row[0]} needs {row[2]} -> {row[3]}" + (f"  ({row[4]})" if row[4] != "-" else ""))
    return {"specs": updates} if updates else {}


def dispatch(state: DevCrewState):
    if state.get("stop_reason"):
        return "report"
    work = [s for s in state["specs"] if s.get("status") == "in_progress"]
    if work:
        return [Send("develop", {"spec": s, "run_id": state["run_id"], "settings": state["settings"]}) for s in work]
    if any(s.get("status") == "done" for s in state["specs"]):
        return "integrate"
    return "report"


async def develop_node(payload: dict):
    spec = payload["spec"]
    registry = await get_registry()
    if payload["settings"].get("verbose", True):
        print(f"  🤖 {spec['assigned_to']} starts spec {spec['id']} (round {spec.get('review_rounds', 0) + 1})")
    update = await supervisor.delegate(spec, registry, payload["run_id"], payload["settings"])
    return {"specs": [update]}


async def reviewer_node(state: DevCrewState):
    updates, alerts = [], []
    for spec in [s for s in state["specs"] if s.get("status") == "in_review"]:
        repo = workspace.run_dir(state["run_id"]) / "specs" / spec["id"]
        verdict = reviewer.review_spec(spec, repo)
        rounds = spec.get("review_rounds", 0) + 1
        history = spec.get("feedback_history", []) + [verdict["issues"]]
        if verdict["approved"]:
            workspace.merge_spec(state["run_id"], spec["id"])
            say(state, f"  🧪 reviewer: spec {spec['id']} APPROVED ({verdict['tests']}, {verdict['hidden_tests']} hidden test file(s)) -> merged")
            updates.append({"id": spec["id"], "status": "done", "review_rounds": rounds, "feedback_history": history})
            audit.write(state["run_id"], "reviewer-agent", "approve", spec=spec["id"], tests=verdict["tests"])
            continue
        for i in verdict["issues"]:
            say(state, f"  🧪 reviewer: spec {spec['id']} ❌ {i}")
        audit.write(state["run_id"], "reviewer-agent", "reject", spec=spec["id"], issues=verdict["issues"])
        if reviewer.same_error_again(history):
            alerts.append(f"watchdog: spec {spec['id']} is stuck on the same error")
            say(state, f"  👀 watchdog: spec {spec['id']} got the same feedback twice -> escalate early")
            updates.append({"id": spec["id"], "status": "escalated", "review_rounds": rounds, "feedback_history": history})
        elif rounds >= LIMITS["max_review_rounds"]:
            say(state, f"  🚨 spec {spec['id']} still failing after {rounds} rounds -> escalate to a human")
            updates.append({"id": spec["id"], "status": "escalated", "review_rounds": rounds, "feedback_history": history})
        else:
            say(state, f"  🔁 spec {spec['id']} goes back to {spec['assigned_to']} with that feedback (round {rounds + 1})")
            updates.append({"id": spec["id"], "status": "in_progress", "review_rounds": rounds,
                            "feedback": verdict["issues"], "feedback_history": history})
    return {"specs": updates, "alerts": alerts}


# ---------------------------------------------------------------------------
# ⑥ Integration, output guardrail, PR, human approval (Class 9)
# ---------------------------------------------------------------------------
async def integrate_node(state: DevCrewState):
    rep = integrator.integrate(state["run_id"], state["specs"])
    say(state, f"  🔗 integration: full suite {rep['passed']} passed, {rep['failed']} failed")
    out = integrator.check(state["run_id"])
    for b in out["block"]:
        say(state, f"  🛡️ OUTPUT GUARDRAIL (block): {b}")
    for f in out["flag"]:
        say(state, f"  🛡️ output guardrail (flag for a human): {f}")
    stop = None
    if not rep["ok"]:
        stop = "integration tests failed: " + "; ".join(rep["failures"][:2])
    elif out["block"]:
        stop = "output guardrail blocked the PR: " + "; ".join(out["block"])
    return {"integration_report": rep, "output_flags": out, "stop_reason": stop}


def after_integrate(state: DevCrewState):
    return "report" if state.get("stop_reason") else "open_pr"


async def open_pr_node(state: DevCrewState):
    pr = integrator.open_pr({**state, "_cost": run_cost(state)}, trace_path=tracing.save(state["trace_id"]))
    audit.write(state["run_id"], "devcrew", "opened PR", path=pr["path"])
    say(state, f"  📬 pull request written to {pr['path']}")
    return {"pr": pr}


async def approve_pr_node(state: DevCrewState):
    auto = state["settings"].get("auto_approve")
    payload = {"gate": "pr", "question": "Approve and merge this pull request?", "pr": state["pr"]["body"],
               "flags": state.get("output_flags", {}).get("flag", [])}
    decision = {"approved": auto, "comment": ""} if auto is not None else interrupt(payload)
    audit.write(state["run_id"], "human", "PR " + ("approved" if decision["approved"] else "changes requested"),
                comment=decision.get("comment", ""))
    if not decision["approved"] and decision.get("comment"):
        saved, why = save_lesson(decision["comment"], source="human_review")
        say(state, f"  🧠 lesson learned {'saved' if saved else 'NOT saved (' + why + ')'}: {decision['comment']!r}")
    return {"pr_approved": decision["approved"], "pr_comment": decision.get("comment", "")}


async def report_node(state: DevCrewState):
    return {}


def build_graph(checkpointer=None):
    g = StateGraph(DevCrewState)
    for name, fn in [("input_guard", input_guard_node), ("requirements", requirements_node),
                     ("prd_critic", prd_critic_node), ("planner", planner_node), ("split", split_node),
                     ("plan_guard", plan_guard_node), ("approve_plan", approve_plan_node),
                     ("supervisor", supervisor_node), ("develop", develop_node), ("reviewer", reviewer_node),
                     ("integrate", integrate_node), ("open_pr", open_pr_node), ("approve_pr", approve_pr_node),
                     ("report", report_node)]:
        g.add_node(name, fn)
    g.add_edge(START, "input_guard")
    g.add_conditional_edges("input_guard", lambda s: "report" if s.get("blocked_reason") else "requirements",
                            ["report", "requirements"])
    g.add_edge("requirements", "prd_critic")
    g.add_conditional_edges("prd_critic", after_critic, ["requirements", "planner", "report"])
    g.add_conditional_edges("planner", after_planner, {"split": "split", "plan_guard": "plan_guard"})
    g.add_edge("split", "planner")
    g.add_conditional_edges("plan_guard", lambda s: "report" if s.get("plan_problems") else "approve_plan",
                            ["report", "approve_plan"])
    g.add_conditional_edges("approve_plan", lambda s: "supervisor" if s.get("plan_approved") else "planner",
                            ["supervisor", "planner"])
    g.add_conditional_edges("supervisor", dispatch, ["develop", "integrate", "report"])
    g.add_edge("develop", "reviewer")
    g.add_edge("reviewer", "supervisor")
    g.add_conditional_edges("integrate", after_integrate, ["open_pr", "report"])
    g.add_edge("open_pr", "approve_pr")
    g.add_edge("approve_pr", "report")
    g.add_edge("report", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())


# ---------------------------------------------------------------------------
# Runner: handles the 👤 pauses (LangGraph interrupt -> ask the human -> resume)
# ---------------------------------------------------------------------------
def default_human(payload: dict) -> tuple[bool, str]:
    if payload["gate"] == "plan":
        ui.section("👤 HUMAN GATE 1: approve the plan")
        ui.table(["spec", "title", "complexity", "depends on", "covers PRD criteria"],
                 [[s["id"], s["title"], s["complexity"], ",".join(s["depends_on"]) or "-",
                   ",".join(map(str, s["covers_criteria"]))] for s in payload["specs"]])
    else:
        ui.section("👤 HUMAN GATE 2: approve the pull request")
        ui.box("PR.md", payload["pr"])
    return ui.ask_human(payload["question"])


async def run_devcrew(request: str, settings: dict | None = None, *, run_id: str | None = None,
                      human=default_human, app=None) -> dict:
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    run_id = run_id or f"run-{uuid.uuid4().hex[:6]}"
    app = app or build_graph()
    config = {"configurable": {"thread_id": run_id}, "recursion_limit": 150}
    with tracing.trace("devcrew-run", request=request[:40]) as trace_id:
        state = await app.ainvoke({"run_id": run_id, "trace_id": trace_id, "request": request,
                                   "requested_by": "class", "settings": settings, "specs": [], "alerts": []}, config)
        while state.get("__interrupt__"):
            payload = state["__interrupt__"][0].value
            with tracing.span(f"human:{payload['gate']}", status="waiting"):
                approved, comment = human(payload)
            state = await app.ainvoke(Command(resume={"approved": approved, "comment": comment}), config)
    state["trace_id"] = trace_id
    state["cost"] = run_cost(state)
    tracing.save(trace_id)
    return state


def outcome(state: dict) -> str:
    if state.get("blocked_reason"):
        return f"BLOCKED: {state['blocked_reason']}"
    if state.get("stop_reason"):
        return f"STOPPED: {state['stop_reason']}"
    if state.get("pr_approved"):
        return "PR APPROVED ✅"
    if state.get("pr"):
        return f"PR CHANGES REQUESTED: {state.get('pr_comment')}"
    return "finished without a PR"
