"""
DEMO 4 · Single draft vs self-critique vs reflection, side by side
==================================================================

Runs the same essay task through all three approaches (quietly), then marks every final
essay with the SAME rubric critic and prints one table: how good is it, and what did it cost?

The marking calls are NOT counted in the cost: in production you'd pay for them only
in the reflection pipeline, where the critic is part of the loop.

Run:   python 04_compare.py   [optional topic]
"""

from __future__ import annotations

import contextlib
import importlib
import io
import sys

from common import RUBRIC, STATS, TOPIC, banner, critique, get_llm, make_task, reset_stats

# Module names that start with a digit can't use a normal `import` statement.
single_draft = importlib.import_module("01_single_draft").single_draft
self_critique = importlib.import_module("02_self_critique").self_critique
reflection = importlib.import_module("03_reflection_agent").reflection

PIPELINES = {
    "Single draft": single_draft,
    "Self-critique": lambda t: self_critique(t, verbose=False),
    "Reflection": lambda t: reflection(t)["draft"],
}


if __name__ == "__main__":
    topic = sys.argv[1] if len(sys.argv) > 1 else TOPIC
    banner("DEMO 4 · Single draft vs self-critique vs reflection")
    get_llm()
    task = make_task(topic)

    results = {}
    for name, pipeline in PIPELINES.items():
        print(f"  running {name} ...")
        reset_stats()
        with contextlib.redirect_stdout(io.StringIO()):  # hide the step-by-step trace
            essay = pipeline(topic)
        cost = dict(STATS)
        results[name] = (critique(task, essay), cost)  # marked by the same critic, not counted in cost

    names = list(PIPELINES)
    print(f"\n  {'':<22}" + "".join(f"{n:<16}" for n in names))
    print(f"  {'-' * 22}" + "-" * 16 * len(names))
    for k in RUBRIC:
        print(f"  {k:<22}" + "".join(f"{str(results[n][0]['scores'][k]) + '/5':<16}" for n in names))
    print(f"  {'-' * 22}" + "-" * 16 * len(names))
    print(f"  {'Overall':<22}" + "".join(f"{results[n][0]['overall']:.1f}/5{'':<11}" for n in names))
    print(f"  {'Acceptable?':<22}" + "".join(f"{'yes' if results[n][0]['acceptable'] else 'no':<16}" for n in names))
    print(f"  {'LLM calls':<22}" + "".join(f"{results[n][1]['llm_calls']:<16}" for n in names))
    print(f"  {'Tokens (approx.)':<22}" + "".join(f"~{results[n][1]['tokens']:<15}" for n in names))

    print(
        "\n  Takeaways:\n"
        "   * Single draft: cheapest and fastest, fine when 'good enough' is good enough.\n"
        "   * Naive self-critique: costs more, and a model marking its own work often rubber-stamps it.\n"
        "   * Reflection with a rubric critic: the best essay, at several times the cost.\n"
        "   * Use reflection where quality matters more than latency, cap the rounds, and measure\n"
        "     with evals that it actually beats a single pass on YOUR tasks.\n"
    )
