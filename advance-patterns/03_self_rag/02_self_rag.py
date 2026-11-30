"""
DEMO 2 · Self-RAG: the agent decides, checks and corrects its own retrieval
===========================================================================

Self-RAG (Asai et al., 2023) turns the one-way RAG pipeline into a LOOP with four
self-checks. The paper trains a model to emit special "reflection tokens"; here (like the
LangGraph tutorials) each check is a small LLM call:

    [Retrieve]  decide      do I need the handbook at all?          no  -> answer directly
    [ISREL]     grade_docs  keep only the chunks that are relevant  none -> rewrite the query, retry
    [ISSUP]     critique    is every claim supported by the chunks? no  -> regenerate, strictly
    [ISUSE]     critique    does the answer address the question?   no  -> rewrite the query, retry

    START -> decide --no--> direct_answer -> END
               |yes
               v
           retrieve -> grade_docs --none relevant--> rewrite -> retrieve ...  (or give_up)
                           |some relevant
                           v
                       generate -> critique --not grounded--> generate (strict)
                                      |      --not useful----> rewrite
                                      v ok
                                     END

Run:   python 02_self_rag.py            (add --graph to print the compiled graph as Mermaid)
"""

from __future__ import annotations

import sys
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from common import (
    NOT_FOUND,
    QUESTIONS,
    STATS,
    banner,
    check_grounded,
    check_useful,
    decide_retrieval,
    generate,
    get_llm,
    grade_document,
    judge,
    reset_stats,
    retrieve,
    rewrite_query,
    say_ai,
    say_user,
    step,
)

MAX_REWRITES = 1  # how many times we may rephrase the query before giving up
MAX_REGENERATIONS = 1  # how many times we may rewrite an ungrounded answer


class State(TypedDict, total=False):
    question: str  # what the user asked (never changes)
    query: str  # what we search with (may be rewritten)
    docs: list[dict]  # the chunks that PASSED the relevance check
    answer: str
    strict: bool  # regenerate using ONLY the context
    rewrites: int
    regenerations: int
    verdict: str  # result of the critique: "ok" | "ungrounded" | "not_useful"


# --- nodes --------------------------------------------------------------------------------
def decide(state: State) -> State:
    need = decide_retrieval(state["question"])
    step("DECIDE", "retrieval needed -> look it up" if need else "no retrieval needed -> answer directly")
    return {"query": state["question"], "rewrites": 0, "regenerations": 0, "strict": False, "verdict": "retrieve" if need else "direct"}


def direct_answer(state: State) -> State:
    return {"answer": generate(state["question"], [])}


def retrieve_node(state: State) -> State:
    docs = retrieve(state["query"], k=2)
    step("RETRIEVE", ", ".join(f"{d['id']} (score {d['score']})" for d in docs))
    return {"docs": docs}


def grade_docs(state: State) -> State:
    kept = []
    for d in state["docs"]:
        relevant = grade_document(state["question"], d)
        step("GRADE", f"{d['id']:<15} {'relevant   -> keep' if relevant else 'irrelevant -> drop'}")
        if relevant:
            kept.append(d)
    return {"docs": kept}


def rewrite(state: State) -> State:
    query = rewrite_query(state["question"])
    step("REWRITE", f"new search query: '{query[:70]}'")
    return {"query": query, "rewrites": state["rewrites"] + 1}


def generate_node(state: State) -> State:
    if state["strict"]:
        step("GENERATE", "again, strictly from the context this time")
    return {"answer": generate(state["question"], state["docs"], strict=state["strict"])}


def critique(state: State) -> State:
    step("DRAFT", state["answer"][:90])
    grounded, unsupported = check_grounded(state["answer"], state["docs"])
    if not grounded:
        step("SUPPORTED?", f"NO, not in the handbook: '{unsupported[:60]}'")
        return {"verdict": "ungrounded"}
    step("SUPPORTED?", "yes, every claim is backed by the chunks")
    if not check_useful(state["question"], state["answer"]):
        step("USEFUL?", "NO, it doesn't answer the question")
        return {"verdict": "not_useful"}
    step("USEFUL?", "yes")
    return {"verdict": "ok"}


def give_up(state: State) -> State:
    step("GIVE UP", "nothing relevant found, so say so instead of guessing")
    return {"answer": NOT_FOUND}


# --- routing (the conditional edges are where the 'self' in Self-RAG lives) ------------------
def after_decide(state: State) -> str:
    return "retrieve" if state["verdict"] == "retrieve" else "direct_answer"


def after_grading(state: State) -> str:
    if state["docs"]:
        return "generate"
    return "rewrite" if state["rewrites"] < MAX_REWRITES else "give_up"


def after_critique(state: State) -> str:
    if state["verdict"] == "ungrounded" and state["regenerations"] < MAX_REGENERATIONS:
        return "regenerate"
    if state["verdict"] == "not_useful" and state["rewrites"] < MAX_REWRITES:
        return "rewrite"
    if state["verdict"] != "ok":
        return "give_up"
    return "done"


def mark_strict(state: State) -> State:
    return {"strict": True, "regenerations": state["regenerations"] + 1}


def build_graph():
    g = StateGraph(State)
    g.add_node("decide", decide)
    g.add_node("direct_answer", direct_answer)
    g.add_node("retrieve", retrieve_node)
    g.add_node("grade_docs", grade_docs)
    g.add_node("rewrite", rewrite)
    g.add_node("generate", generate_node)
    g.add_node("critique", critique)
    g.add_node("mark_strict", mark_strict)
    g.add_node("give_up", give_up)

    g.add_edge(START, "decide")
    g.add_conditional_edges("decide", after_decide, ["retrieve", "direct_answer"])
    g.add_edge("direct_answer", END)
    g.add_edge("retrieve", "grade_docs")
    g.add_conditional_edges("grade_docs", after_grading, ["generate", "rewrite", "give_up"])
    g.add_edge("rewrite", "retrieve")
    g.add_edge("generate", "critique")
    g.add_conditional_edges(
        "critique", after_critique, {"regenerate": "mark_strict", "rewrite": "rewrite", "give_up": "give_up", "done": END}
    )
    g.add_edge("mark_strict", "generate")
    g.add_edge("give_up", END)
    return g.compile()


GRAPH = build_graph()


def self_rag(question: str) -> str:
    return GRAPH.invoke({"question": question})["answer"]


if __name__ == "__main__":
    banner("DEMO 2 · Self-RAG: decide, grade, check, correct")
    get_llm()
    for item in QUESTIONS:
        reset_stats()
        say_user(item["q"])
        answer = self_rag(item["q"])
        say_ai(answer)
        step("RESULT", f"{judge(answer, item)}   ({item['why']})")
        step("COST", f"{STATS['llm_calls']} LLM calls, {STATS['retrievals']} retrieval(s), ~{STATS['tokens']} tokens")

    print(
        "\n  What changed:\n"
        "   * [Retrieve] Small talk skipped retrieval entirely.\n"
        "   * [ISREL]    Irrelevant chunks were DROPPED, then the query was rewritten and retried.\n"
        "   * [ISSUP]    The stale '3 years' claim was caught and the answer regenerated.\n"
        "   * Nothing relevant for parental leave, so it said 'I don't know' instead of guessing.\n"
        "   * Contractors: the employee-leave chunk was rejected, the rewrite found 'contingent workers'.\n"
        "\n"
        "  What did NOT change (a limitation to know):\n"
        "   * London: the OLD 2022 chunk IS relevant and DOES support the answer, so every check\n"
        "     passed and the answer is still out of date. Self-RAG checks relevance and support,\n"
        "     not freshness. Fix that in the data: remove superseded docs, or store an\n"
        "     'effective_date' as metadata and filter or re-rank on it.\n"
        "\n"
        "   The price: more LLM calls per question. Run 03_compare.py for the side-by-side.\n"
    )
    if "--graph" in sys.argv:
        print("  The compiled LangGraph (paste into https://mermaid.live):\n")
        print(GRAPH.get_graph().draw_mermaid())
