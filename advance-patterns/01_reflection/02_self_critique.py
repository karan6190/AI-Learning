"""
DEMO 2 · Naive self-critique: "review your essay and improve it"
================================================================

The simplest form of reflection: the SAME model, with NO rubric and NO separate critic, is
asked to review its own draft and rewrite it. It stops as soon as it says "no changes needed".

    task -> write_draft -> self_review --changed--> self_review ... --no change--> essay
                              (one call reviews AND rewrites)

It's cheap and easy, and it shows the most common failure mode: the RUBBER-STAMP CRITIC.
A model marking its own homework tends to call it "clear and well organised", polish a few
words and miss the real problems (no thesis, no evidence, no counter-argument).

We score the first and final drafts with the independent rubric critic, for marking only.

Run:   python 02_self_critique.py   [optional topic]
"""

from __future__ import annotations

import sys

from common import STATS, TOPIC, banner, critique, get_llm, make_task, reset_stats, self_review, show_essay, step, write_draft

MAX_ROUNDS = 2  # self-review rounds after the first draft


def self_critique(topic: str, verbose: bool = True) -> str:
    task = make_task(topic)
    essay = write_draft(task)
    if verbose:
        show_essay("Draft v1", essay)
    for rnd in range(1, MAX_ROUNDS + 1):
        review, changed, essay = self_review(task, essay)
        if verbose:
            step(f"SELF #{rnd}", f"\"{review}\"")
        if not changed:
            if verbose:
                step("STOP", "the model says its own essay needs no more changes")
            break
        if verbose:
            show_essay(f"Draft v{rnd + 1} (self-revised)", essay)
    return essay


if __name__ == "__main__":
    topic = sys.argv[1] if len(sys.argv) > 1 else TOPIC
    banner("DEMO 2 · Naive self-critique (same model, no rubric)")
    get_llm()
    task = make_task(topic)
    step("TASK", task)

    reset_stats()
    final = self_critique(topic)
    cost = dict(STATS)

    print("\n  Independent marking of the FINAL draft (same rubric as demo 3):")
    c = critique(task, final)
    for k, v in c["scores"].items():
        step("", f"{k:<10} {v}/5")
    step("OVERALL", f"{c['overall']:.1f} / 5   ->  {'ACCEPTABLE' if c['acceptable'] else 'still NEEDS WORK'}")
    step("COST", f"{cost['llm_calls']} LLM calls, ~{cost['tokens']} tokens")

    print(
        "\n  What to notice:\n"
        "   * The self-review praised its own essay and only polished the wording.\n"
        "   * It stopped because IT decided it was done, not because the essay met a standard.\n"
        "   * Same model, same blind spots, no criteria, no evidence: a rubber-stamp critic.\n"
        "   * (A strong real model may do better than the mock here. Compare the scores in demo 4.)\n"
    )
