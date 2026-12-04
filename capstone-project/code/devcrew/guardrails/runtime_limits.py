"""🛡️ L6 · Runtime limits (Class 8): budgets, timeouts and the circuit breaker.

"Autonomous doesn't mean unlimited." The orchestrator calls check_budget() between steps.
"""

from __future__ import annotations

import time

from devcrew import llm
from devcrew.config import LIMITS


def run_cost(state: dict) -> float:
    return llm.STATS["cost"] - state.get("cost_start", 0.0)


def check_budget(state: dict, limits: dict | None = None) -> str | None:
    """Return a reason to STOP the whole run, or None to carry on."""
    lim = {**LIMITS, **(limits or {})}
    cost = run_cost(state)
    if cost > lim["max_cost_per_run"]:
        return f"budget exceeded: ${cost:.4f} > ${lim['max_cost_per_run']}"
    started = state.get("started_at")
    if started and (time.time() - started) / 60 > lim["max_minutes_per_run"]:
        return f"run took longer than {lim['max_minutes_per_run']} minutes"
    escalated = [s["id"] for s in state.get("specs", []) if s.get("status") == "escalated"]
    if len(escalated) >= lim["max_failed_specs"]:
        return f"circuit breaker: {len(escalated)} specs failed ({', '.join(escalated)}), stopping the run"
    return None
