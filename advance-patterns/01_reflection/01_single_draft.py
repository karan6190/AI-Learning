"""
DEMO 1 · The baseline: one LLM call, one draft
==============================================

This is what you get without reflection: the model's FIRST draft, shipped as-is.

We then run the critic over it, ONLY to show where it falls short. The single-draft
pipeline itself never sees that feedback, so it can't act on it.

    task -> write_draft -> essay        (1 LLM call)

Run:   python 01_single_draft.py                         (default topic)
       python 01_single_draft.py "Should cities ban cars from their centres?"
"""

from __future__ import annotations

import sys

from common import STATS, TOPIC, banner, critique, get_llm, make_task, reset_stats, show_critique, show_essay, step, write_draft


def single_draft(topic: str) -> str:
    return write_draft(make_task(topic))


if __name__ == "__main__":
    topic = sys.argv[1] if len(sys.argv) > 1 else TOPIC
    banner("DEMO 1 · Single draft (no reflection)")
    get_llm()
    step("TASK", make_task(topic))

    reset_stats()
    essay = single_draft(topic)
    cost = dict(STATS)
    show_essay("Draft v1 = final answer", essay)

    print("\n  How good is it? (The critic is run here for marking only: the pipeline never sees this.)")
    show_critique(critique(make_task(topic), essay))
    step("COST", f"{cost['llm_calls']} LLM call, ~{cost['tokens']} tokens")

    print(
        "\n  What to notice:\n"
        "   * A first draft is usually *almost* right: fluent, on topic, and still weak against a rubric.\n"
        "   * The critic can see the problems, so the knowledge to fix them is there.\n"
        "   * Nothing in a single-call pipeline USES that knowledge. Demos 2 and 3 do.\n"
    )
