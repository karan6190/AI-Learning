"""
DEMO 1 · Basic RAG: retrieve -> stuff into the prompt -> generate
=================================================================

Classic ("naive") RAG is a fixed, one-way pipeline:

    question -> [retrieve top-k chunks] -> [put them in the prompt] -> [LLM answers] -> done

It never asks itself any questions:
  * Did I even NEED to retrieve?            (it always does)
  * Are these chunks actually RELEVANT?     (it trusts whatever the retriever returns)
  * Is my answer SUPPORTED by the chunks?   (it never checks)
  * Did I actually ANSWER the question?     (it never checks)

The questions are chosen to hit the classic ways RAG goes wrong:

    small talk          retrieves anyway                        (wasted cost)
    work from home      words match the handbook                (works fine)
    food on trips       'food' vs 'meal allowance'              (vocabulary mismatch)
    laptops             model's own stale belief leaks in       (unsupported claim)
    parental leave      not in the handbook at all              (should say "I don't know")
    contractors         FALSE RETRIEVAL: employee chunk wins,   'contingent workers' chunk missed
    London hotels       FALSE RETRIEVAL: old 2022 chunk wins,   2025 update missed

The retriever ALWAYS returns top-k, and basic RAG trusts it blindly. Whatever is in those
chunks, the model answers from it. If the right chunk never arrives, the model can't use it.

Run:   python 01_basic_rag.py
"""

from common import QUESTIONS, STATS, banner, generate, get_llm, judge, reset_stats, retrieve, say_ai, say_user, step

# Why each question can go wrong. Printed only for the questions that actually failed in this
# run (a real LLM may get some of them right; the false retrievals usually fail either way).
WHY_IT_FAILED = {
    "How much can I spend on food when travelling?":
        "'food' didn't match 'meal allowance', so the retriever returned the wrong chunks\n"
        "       and the pipeline answered from them anyway.",
    "How often are laptops replaced?":
        "the model mixed its own (stale) belief into the answer, and nothing checked it\n"
        "       against the handbook.",
    "How much parental leave do I get?":
        "the topic isn't in the handbook, but a chunk about 'leave' came back, so it\n"
        "       answered a different question instead of saying 'I don't know'.",
    "How many days of annual leave do contractors get?":
        "FALSE RETRIEVAL: the EMPLOYEE leave chunk matched the words. The contractor rule\n"
        "       says 'contingent workers', so it was never retrieved.",
    "What is the hotel limit in London?":
        "FALSE RETRIEVAL: the OLD 2022 rate matched the words. The 2025 update says\n"
        "       'accommodation in the capital', so it was never retrieved.",
}


def basic_rag(question: str) -> str:
    docs = retrieve(question, k=2)
    step("RETRIEVE", ", ".join(f"{d['id']} (score {d['score']})" for d in docs))
    return generate(question, docs)


if __name__ == "__main__":
    banner("DEMO 1 · Basic RAG: always retrieve, never check")
    get_llm()
    failed, scored = [], 0
    for item in QUESTIONS:
        reset_stats()
        say_user(item["q"])
        answer = basic_rag(item["q"])
        say_ai(answer)
        verdict = judge(answer, item)
        step("RESULT", f"{verdict}   ({item['why']})")
        step("COST", f"{STATS['llm_calls']} LLM call, {STATS['retrievals']} retrieval, ~{STATS['tokens']} tokens")
        if verdict != "n/a":
            scored += 1
        if verdict == "WRONG":
            failed.append(item["q"])

    print(f"\n  Score: {scored - len(failed)}/{scored} correct.")
    print("\n  What went wrong in this run:")
    print("   * Small talk still triggered a retrieval (wasted cost, and noise in the prompt).")
    for q in failed:
        print(f"   * {q}\n       -> {WHY_IT_FAILED.get(q, 'the retrieved chunks did not lead to the right answer.')}")
    print(
        "\n  The retriever ALWAYS returns top-k, and basic RAG trusts it blindly.\n"
        "  Nothing checks relevance, nothing checks the answer. -> demo 2: Self-RAG\n"
    )
