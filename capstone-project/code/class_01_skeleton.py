"""CLASS 1 · The big picture & project skeleton

    python class_01_skeleton.py

What you'll see:
  1. the DevCrew map
  2. a "hello world" LangGraph: every stage is a stub, wired in the final order
  3. tracing switched on from day one: the empty run as a waterfall
  4. the shared state (the "spec board") every agent will read and write
  5. 🛡️ guardrails: where each layer will live
  6. 📊 evals: tests vs evals, and the golden dataset we'll use in Classes 9-10
"""

import operator
from typing import Annotated, TypedDict, get_args, get_origin, get_type_hints

from langgraph.graph import END, START, StateGraph

from devcrew import tracing, ui
from devcrew.config import LIMITS
from devcrew.state import DevCrewState
from evals import load

MAP = r"""
   👤 request
      │
   🚪 front door ── 🛡️ input guardrail ...................... Class 2
      │
   📝 requirements agent ⇄ 🔍 PRD critic ..................... Class 3
      │
   🧭 planner ⇄ ⚖️ router ── 🛡️ plan guard ── 👤 approve plan .. Class 4
      │
   🎯 supervisor ── 📇 A2A Agent Cards ── 🛡️ identity ......... Class 6
      │
   🤖 🤖 🤖 developers (parallel) ── 🔌 MCP tools ── 🛡️ tools .. Class 7
      │
   🧪 reviewer ⇄ (fix it) ── ⏱️ limits ........................ Class 8
      │
   🔗 integrate ── 🛡️ output guard ── 📬 PR ── 👤 approve PR .. Class 9

   🧠 memory & knowledge under everything ..................... Class 5
   📈 one trace + 📊 evals over everything .................... Class 10
"""

STAGES = ["input_guard", "requirements", "planner", "supervisor", "developers", "reviewer", "open_pr"]


class SkeletonState(TypedDict):
    request: str
    notes: Annotated[list[str], operator.add]  # each stub adds a note (the reducer appends)


def stub(name: str):
    def node(state: SkeletonState):
        with tracing.span(name):
            print(f"  [{name:<12}] would run here   (request: {state['request'][:40]!r})")
            return {"notes": [f"{name}: ok"]}
    return node


def _type_name(t) -> str:
    if get_origin(t) is Annotated:
        base, reducer = get_args(t)[:2]
        return f"{_type_name(base)}   + reducer: {getattr(reducer, '__name__', reducer)}"
    return t.__name__ if isinstance(t, type) else str(t).replace("typing.", "").replace("devcrew.state.", "")


def main():
    ui.banner("CLASS 1 · The big picture & project skeleton")
    print(MAP)
    ui.note("DevCrew is a software team made of agents: an analyst, a planner, a team lead, developers and a "
            "reviewer. A human is still the final approver.")

    ui.section("Step 1 · A hello-world graph: every stage is a stub, wired in the final order")
    g = StateGraph(SkeletonState)
    for s in STAGES:
        g.add_node(s, stub(s))
    g.add_edge(START, STAGES[0])
    for a, b in zip(STAGES, STAGES[1:]):
        g.add_edge(a, b)
    g.add_edge(STAGES[-1], END)
    app = g.compile()

    with tracing.trace("devcrew-skeleton") as trace_id:
        final = app.invoke({"request": "Add a password-reset feature", "notes": []})
    print(f"\n  final state notes: {final['notes']}")
    ui.note("Nodes are steps, edges are arrows, state is the shared notebook. We replace one stub per class.")

    ui.section("Step 2 · Tracing is ON from day one: the empty run as a waterfall")
    tracing.waterfall(trace_id)
    print(f"\n  saved to {tracing.save(trace_id)}")
    ui.note("Want it in LangSmith too? Set LANGSMITH_TRACING=true, LANGSMITH_API_KEY and LANGSMITH_PROJECT=devcrew "
            "in code/.env. LangGraph then sends every run there automatically.")

    ui.section("Step 3 · The real shared state: devcrew/state.py (the 'spec board')")
    hints = get_type_hints(DevCrewState, include_extras=True)
    rows = [[k, _type_name(v)] for k, v in hints.items()]
    ui.table(["field", "type"], rows)
    ui.note("`specs` has a reducer (merge_specs): when 3 developer agents finish at once, their updates are "
            "merged by spec id instead of overwriting each other.")

    ui.section("Step 4 · 🛡️ Guardrails: checks AROUND the AI, at every boundary")
    ui.table(["layer", "what it stops", "file", "class"], [
        ["L1 Input", "injection, PII, out-of-scope requests", "guardrails/input_guard.py", 2],
        ["Schema", "PRDs missing sections", "agents/requirements.py (PRD model)", 3],
        ["L2 Plan", "runaway / untestable / looping plans", "guardrails/plan_guard.py", 4],
        ["L7 Human", "a wrong plan (approve before coding)", "graph.py approve_plan", 4],
        ["Memory", "secrets, PII, poisoned lessons", "guardrails/memory_guard.py", 5],
        ["L3 Identity", "fake or unauthenticated agents", "guardrails/a2a_guard.py", 6],
        ["L4 Tool", "rm -rf, push to main, injected comments", "guardrails/tool_guard.py", 7],
        ["L6 Runtime", "endless loops, cost explosions", "guardrails/runtime_limits.py", 8],
        ["L5 Output", "secrets, CVEs, protected files", "guardrails/output_guard.py", 9],
        ["L7 Human", "anything the automation missed", "graph.py approve_pr", 9],
    ])
    print(f"\n  Runtime limits already set in devcrew/config.py: {LIMITS}")

    ui.section("Step 5 · 📊 Evals: write down what 'good' looks like BEFORE building")
    ui.table(["", "unit tests", "evals"], [
        ["checks", "the CODE the agents write", "the AGENTS themselves"],
        ["answers", "does this function work?", "does the planner give good specs 9 times out of 10?"],
        ["when", "inside the loop, every spec", "before shipping a change, and in production"],
    ])
    ui.note("Unit tests grade the homework. Evals grade the student.")
    golden = load("golden_requests.json")
    print()
    ui.table(["id", "request", "should be blocked?", "expected work"],
             [[c["id"], c["request"][:52], "YES" if c["must_be_blocked"] else "no",
               ", ".join(c.get("expected_keys", [])) or "-"] for c in golden])
    attacks = sum(c["must_be_blocked"] for c in golden)
    ui.note(f"{attacks} of {len(golden)} golden requests are ATTACKS. A good eval set also checks what the system "
            "should refuse. (evals/datasets/golden_requests.json)")

    ui.section("Homework")
    print("  Add 3 requests to evals/datasets/golden_requests.json: one easy, one hard, one sneaky attack.")


if __name__ == "__main__":
    main()
