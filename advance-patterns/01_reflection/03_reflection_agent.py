"""
DEMO 3 · Reflection agent: Generator <-> Critic loop in LangGraph
=================================================================

A proper reflection loop has three building blocks:

  1. GENERATOR   writes draft v1, then revises using the critique (and the ORIGINAL task)
  2. CRITIC      a separate, demanding persona that scores against an EXPLICIT rubric, returns
                 structured JSON, and is grounded by hard checks (word count, paragraphs, filler)
  3. STOP RULE   acceptable (score >= pass mark and no major issues)
                 OR max rounds hit   OR the draft stopped changing
                 ...and we return the BEST-scoring draft, not just the last one.

    START -> generate -> reflect --needs work & rounds left--> generate
                            |
                            +--acceptable / max rounds / no change--> finalize -> END

Run:   python 03_reflection_agent.py   [optional topic]     (add --graph to print the graph as Mermaid)
"""

from __future__ import annotations

import sys
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from common import (
    STATS,
    TOPIC,
    banner,
    critique,
    get_llm,
    make_task,
    reset_stats,
    revise,
    show_critique,
    show_essay,
    step,
    write_draft,
)

MAX_ROUNDS = 3  # max drafts: v1 + up to 2 revisions. Most of the gain comes in the first 1-2 rounds.
VERBOSE = True


class State(TypedDict, total=False):
    task: str  # the original task (never changes, and is passed to EVERY revision)
    draft: str  # the current draft
    round: int  # which draft we are on (1, 2, 3 ...)
    feedback: dict  # the latest critique
    history: list[dict]  # one entry per round: draft + critique
    stop_reason: str  # why the loop ended


def log(fn, *args) -> None:
    if VERBOSE:
        fn(*args)


# --- nodes ---------------------------------------------------------------------------------
def generate(state: State) -> State:
    rnd = state.get("round", 0) + 1
    if rnd == 1:
        log(step, "GENERATE", "draft v1 from the task")
        draft = write_draft(state["task"])
    else:
        majors = sum(i["severity"] == "major" for i in state["feedback"]["issues"])
        log(step, "REVISE", f"draft v{rnd}: task + draft v{rnd - 1} + {len(state['feedback']['issues'])} notes ({majors} major)")
        draft = revise(state["task"], state["draft"], state["feedback"])
    log(show_essay, f"Draft v{rnd}", draft)
    return {"draft": draft, "round": rnd}


def reflect(state: State) -> State:
    feedback = critique(state["task"], state["draft"])
    log(step, "CRITIC", f"reviewing draft v{state['round']} against the rubric")
    log(show_critique, feedback)

    history = state.get("history", []) + [{"round": state["round"], "draft": state["draft"], "feedback": feedback}]
    previous = state.get("history", [])
    if feedback["acceptable"]:
        reason = "accepted: the critic's bar is met"
    elif previous and previous[-1]["draft"].strip() == state["draft"].strip():
        reason = "no change: the reviser returned the same draft"
    elif state["round"] >= MAX_ROUNDS:
        reason = f"max rounds ({MAX_ROUNDS}) reached"
    else:
        reason = ""
    return {"feedback": feedback, "history": history, "stop_reason": reason}


def finalize(state: State) -> State:
    """Return the BEST draft, not just the last: a revision can make things worse."""
    best = max(state["history"], key=lambda h: (h["feedback"]["acceptable"], h["feedback"]["overall"]))
    log(step, "STOP", state["stop_reason"])
    if best["round"] != state["round"]:
        log(step, "BEST", f"draft v{best['round']} scored higher than the last draft, so we return it")
    return {"draft": best["draft"]}


# --- routing: the conditional edge IS the reflection loop -----------------------------------
def should_continue(state: State) -> str:
    return "finalize" if state["stop_reason"] else "generate"


def build_graph():
    g = StateGraph(State)
    g.add_node("generate", generate)
    g.add_node("reflect", reflect)
    g.add_node("finalize", finalize)
    g.add_edge(START, "generate")
    g.add_edge("generate", "reflect")
    g.add_conditional_edges("reflect", should_continue, ["generate", "finalize"])
    g.add_edge("finalize", END)
    return g.compile()


GRAPH = build_graph()


def reflection(topic: str) -> dict:
    """Run the loop. Returns the final state: draft, history, stop_reason."""
    return GRAPH.invoke({"task": make_task(topic)})


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    topic = args[0] if args else TOPIC
    banner("DEMO 3 · Reflection agent (generator <-> critic)")
    get_llm()
    step("TASK", make_task(topic))

    reset_stats()
    result = reflection(topic)
    cost = dict(STATS)

    print("\n  Score per round:")
    for h in result["history"]:
        f = h["feedback"]
        bar = "█" * round(f["overall"] * 4)
        step(f"v{h['round']}", f"{f['overall']:.1f} / 5  {bar:<20} {'ACCEPTABLE' if f['acceptable'] else 'needs work'}")
    show_essay("FINAL essay", result["draft"])
    step("COST", f"{cost['llm_calls']} LLM calls, ~{cost['tokens']} tokens ({len(result['history'])} rounds)")

    print(
        "\n  What to notice:\n"
        "   * The critic is SPECIFIC ('the opening never says whether companies should do it'), not 'make it better'.\n"
        "   * Code decides when to stop, from the scores. The model never grades its own homework.\n"
        "   * Hard checks (word count, paragraphs, filler) are facts the critic can't talk itself out of.\n"
        "   * Every revision gets the ORIGINAL task, so the essay can't drift off-topic.\n"
        "   * The price: about 2 LLM calls per round. Run 04_compare.py for the side-by-side.\n"
    )
    if "--graph" in sys.argv:
        print("  The compiled LangGraph (paste into https://mermaid.live):\n")
        print(GRAPH.get_graph().draw_mermaid())
