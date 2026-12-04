"""📊 Class 6 eval: routing accuracy. Did the supervisor pick the RIGHT agent (or escalate)?"""

import asyncio

from devcrew import ui
from devcrew.agents.supervisor import assign, start_agents
from evals import load


async def _run(include_rogue: bool = True) -> dict:
    registry = await start_agents(include_rogue=include_rogue)
    rows, correct = [], 0
    for i, case in enumerate(load("routing.json")):
        spec = {"id": f"R{i}", "title": case["title"], "acceptance_criteria": [], "status": "todo", "depends_on": []}
        update = assign([spec], registry)[0]
        got = update.get("assigned_to") or "ESCALATE"
        ok = got == case["expected"]
        correct += ok
        rows.append([case["title"][:46], update.get("skill", "?"), got, case["expected"], "✅" if ok else "❌"])
    return {"routing_accuracy": correct / len(rows), "rows": rows}


def run(include_rogue: bool = True) -> dict:
    return asyncio.run(_run(include_rogue))


def show(r: dict) -> None:
    ui.table(["spec", "skill", "picked", "expected", "ok?"], r["rows"])
    ui.step("Accuracy", f"{r['routing_accuracy']:.0%}")


if __name__ == "__main__":
    show(run())
