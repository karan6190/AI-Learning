"""🛡️ L2 · Plan guardrail (Class 4): checks the planner's specs BEFORE a human sees them.

  * not too many specs (a runaway plan costs a fortune)
  * every spec has acceptance criteria (no criteria = no way to test it)
  * dependencies point at real specs and don't form a loop
"""

from __future__ import annotations

from devcrew.config import LIMITS


def has_cycle(specs: list[dict]) -> bool:
    """True if the depends_on links loop back on themselves (A needs B needs A)."""
    graph = {s["id"]: list(s.get("depends_on", [])) for s in specs}
    visiting, done = set(), set()

    def visit(node: str) -> bool:
        if node in done:
            return False
        if node in visiting:
            return True
        visiting.add(node)
        if any(visit(n) for n in graph.get(node, []) if n in graph):
            return True
        visiting.discard(node)
        done.add(node)
        return False

    return any(visit(n) for n in graph)


def check_plan(specs: list[dict]) -> list[str]:
    problems = []
    if not specs:
        problems.append("the plan has no specs")
    if len(specs) > LIMITS["max_specs"]:
        problems.append(f"too many specs ({len(specs)} > {LIMITS['max_specs']})")
    ids = {s["id"] for s in specs}
    for s in specs:
        if not s.get("acceptance_criteria"):
            problems.append(f"spec {s['id']} has no acceptance criteria")
        for d in s.get("depends_on", []):
            if d not in ids:
                problems.append(f"spec {s['id']} depends on unknown spec {d!r}")
        if s.get("complexity") == "high":
            problems.append(f"spec {s['id']} is still 'high' complexity, split it")
    if has_cycle(specs):
        problems.append("dependencies form a loop")
    return problems
