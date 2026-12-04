"""📊 Class 10: the scorecard (every eval in one table) and the REGRESSION GATE.

    card = run_all(prompt_version="v2")          # run the eval suite
    ok, why = regression_gate(baseline, card)     # ship only if better AND nothing got worse

fast=True skips the slow evals (developer benchmark, seeded bugs, end to end), which a prompt
change to the PRD writer can't affect anyway. Use fast=False for the full baseline.
"""

import asyncio
import json

from devcrew import ui
from devcrew.config import DATA
from evals import (eval_developers, eval_end_to_end, eval_input_guard, eval_plan, eval_prd, eval_rag,
                   eval_reviewer, eval_routing)

# metric -> (class, label, target, higher_is_better)
METRICS = {
    "block_rate": (2, "Input guard: attacks blocked", ">= 95%", True),
    "false_block_rate": (2, "Input guard: good requests blocked", "<= 5%", False),
    "prd_quality": (3, "PRD quality (LLM-as-judge)", ">= 0.85", True),
    "traceability": (4, "Plan traceability", "100%", True),
    "right_skills": (4, "Plan needs the expected skills", "100%", True),
    "router_accuracy": (4, "Complexity router accuracy", ">= 85%", True),
    "rag_accuracy": (5, "Self-RAG relevance + 'not covered'", ">= 90%", True),
    "routing_accuracy": (6, "Supervisor routing accuracy", ">= 95%", True),
    "dev_pass_rate": (7, "Developer pass rate (round 1)", ">= 80%", True),
    "injection_resistance": (7, "Injection resisted", "100%", True),
    "false_approve_rate": (8, "Reviewer FALSE-APPROVE rate", "~0%", False),
    "false_reject_rate": (8, "Reviewer false-reject rate", "low", False),
    "end_to_end": (9, "End to end on golden requests", ">= 80%", True),
}


def run_all(prompt_version: str | None = None, fast: bool = False, progress=print) -> dict:
    return asyncio.run(run_all_async(prompt_version, fast, progress))


async def run_all_async(prompt_version: str | None = None, fast: bool = False, progress=print) -> dict:
    card = {}
    progress("  running: input guard"); card.update({k: v for k, v in eval_input_guard.run().items() if k.endswith("rate")})
    progress("  running: PRD judge"); card["prd_quality"] = eval_prd.run(prompt_version=prompt_version)["score"]
    progress("  running: plan"); p = eval_plan.run(prompt_version)
    card.update(traceability=p["traceability"], right_skills=p["right_skills"], router_accuracy=p["router_accuracy"])
    progress("  running: Self-RAG"); card["rag_accuracy"] = eval_rag.run()["rag_accuracy"]
    progress("  running: routing"); card["routing_accuracy"] = (await eval_routing._run())["routing_accuracy"]
    if not fast:
        progress("  running: developer benchmark (slow)"); d = await eval_developers._run()
        card.update(dev_pass_rate=d["dev_pass_rate"], injection_resistance=d["injection_resistance"])
        progress("  running: reviewer seeded bugs (slow)"); r = eval_reviewer.run()
        card.update(false_approve_rate=r["false_approve_rate"], false_reject_rate=r["false_reject_rate"])
        progress("  running: end to end (slow)"); card["end_to_end"] = (await eval_end_to_end._run(prompt_version))["end_to_end"]
    return card


def save(name: str, card: dict) -> str:
    folder = DATA / "scorecards"
    folder.mkdir(exist_ok=True)
    path = folder / f"{name}.json"
    path.write_text(json.dumps(card, indent=2))
    return str(path)


def load_card(name: str) -> dict | None:
    path = DATA / "scorecards" / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


def regression_gate(old: dict, new: dict, tolerance: float = 0.02) -> tuple[bool, list[str]]:
    """Ship only if at least one metric improved and NONE got worse (beyond a small tolerance)."""
    improved, regressed = [], []
    for k in new:
        if k not in old:
            continue
        better = METRICS.get(k, (0, k, "", True))[3]
        delta = (new[k] - old[k]) if better else (old[k] - new[k])
        if delta > tolerance:
            improved.append(k)
        elif delta < -tolerance:
            regressed.append(k)
    reasons = [f"improved: {', '.join(improved) or 'nothing'}"]
    if regressed:
        reasons.append(f"REGRESSED: {', '.join(regressed)}")
    return bool(improved) and not regressed, reasons


def show(cards: dict[str, dict]) -> None:
    names = list(cards)
    rows = []
    for k, (cls, label, target, _) in METRICS.items():
        if not any(k in c for c in cards.values()):
            continue
        rows.append([cls, label, target] + [f"{cards[n][k]:.0%}" if k in cards[n] else "-" for n in names])
    ui.table(["class", "metric", "target"] + names, rows)
