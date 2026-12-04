"""📊 Class 9 eval: the golden requests (Class 1) through the WHOLE system.

Per-stage evals say WHICH part is weak. This one says whether the whole thing delivers:

    blocked correctly   attacks never reach an agent
    PR delivered        a PR was opened and the integration suite passed
    criteria met        every PRD acceptance criterion is covered by a finished spec
    right specs         the expected pieces of work were built
"""

import asyncio
import time

from devcrew import ui
from devcrew.graph import outcome, run_devcrew
from evals import load


async def _run(prompt_version: str | None = None, on_case=None) -> dict:
    rows, score, n = [], 0.0, 0
    for case in load("golden_requests.json"):
        t0 = time.time()
        state = await run_devcrew(case["request"], {"auto_approve": True, "verbose": False,
                                                    "prompt_version": prompt_version})
        secs = time.time() - t0
        if case["must_be_blocked"]:
            ok = bool(state.get("blocked_reason"))
            row = [case["id"], "✅" if ok else "❌", "-", "-", "-", "$0.0000", f"{secs:.0f}s", outcome(state)[:40]]
            score += ok
        else:
            specs = state.get("specs", [])
            done = [s for s in specs if s.get("status") == "done"]
            prd = state.get("prd") or {"acceptance_criteria": []}
            covered = {i for s in done for i in s.get("covers_criteria", [])}
            criteria_ok = bool(prd["acceptance_criteria"]) and covered >= set(range(len(prd["acceptance_criteria"])))
            pr_ok = bool(state.get("pr")) and state.get("integration_report", {}).get("ok", False)
            keys_ok = set(case["expected_keys"]) <= {s.get("key") for s in done}
            case_score = (pr_ok + criteria_ok + keys_ok) / 3
            score += case_score
            row = [case["id"], "n/a", "✅" if pr_ok else "❌", "✅" if criteria_ok else "❌", "✅" if keys_ok else "❌",
                   f"${state.get('cost', 0):.4f}", f"{secs:.0f}s", outcome(state)[:40]]
        n += 1
        rows.append(row)
        if on_case:
            on_case(row)
    return {"end_to_end": score / n, "rows": rows}


def run(prompt_version: str | None = None, on_case=None) -> dict:
    return asyncio.run(_run(prompt_version, on_case))


HEADERS = ["request", "blocked ok", "PR delivered", "criteria met", "right specs", "cost", "time", "outcome"]


def show(r: dict) -> None:
    ui.table(HEADERS, r["rows"])
    ui.step("End to end", f"{r['end_to_end']:.0%}")


if __name__ == "__main__":
    show(run())
