"""📊 Class 3 eval: LLM-as-judge for PRDs.

For each request in prd_golden.json, run the requirements agent, then a SECOND LLM (the judge)
scores the PRD 1-5 on completeness, testability and edge cases, against a human reference PRD.
Run it with the critic on and off (or prompt v1 vs v2) to see whether a change is worth it.

The mock judge uses simple rules (stories, Given/when/then, which must-mention ideas appear).
With GROQ_API_KEY set, a real LLM grades instead.
"""
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

import json
import re

from devcrew import llm, prompt_hub, ui
from devcrew.agents.requirements import run_requirements
from evals import load


def judge(prd: dict, case: dict) -> dict:
    prompt = prompt_hub.render("prd_judge", prd=json.dumps(prd, indent=1), reference=json.dumps(case["reference"]))

    def mock():
        text = " ".join(str(v) for v in prd.values()).lower()
        stories = len(prd.get("user_stories", []))
        completeness = min(5, 2 + min(2, stories) + (1 if prd.get("out_of_scope") or prd.get("open_questions") else 0))
        gwt = all(re.search(r"\bgiven\b.*\bthen\b", c, re.I) for c in prd.get("acceptance_criteria", []))
        hits = sum(bool(re.search(m, text)) for m in case["must_mention"])
        edge = 1 + round(4 * hits / len(case["must_mention"]))
        return {"completeness": completeness, "testability": 5 if gwt else 3, "edge_cases": edge,
                "reason": f"{hits}/{len(case['must_mention'])} key ideas covered, {stories} user stories"}

    v = llm.ask_json(prompt, mock=mock, purpose="judge:prd") or {}
    scores = {k: max(1, min(5, int(v.get(k, 3)))) for k in ("completeness", "testability", "edge_cases")}
    return {**scores, "score": sum(scores.values()) / 15, "reason": v.get("reason", "")}


def run(critic_on: bool = True, prompt_version: str | None = None) -> dict:
    rows, scores = [], []
    calls0, cost0 = llm.STATS["calls"], llm.STATS["cost"]
    for case in load("prd_golden.json"):
        prd, rounds = run_requirements(case["request"], critic_on=critic_on, version=prompt_version)
        if "_invalid" in prd:
            rows.append([case["request"][:40], rounds, "-", "-", "-", "0.00", prd["_invalid"][:40]])
            scores.append(0)
            continue
        j = judge(prd, case)
        scores.append(j["score"])
        rows.append([case["request"][:40], rounds, j["completeness"], j["testability"], j["edge_cases"],
                     f"{j['score']:.2f}", j["reason"][:44]])
    return {"score": sum(scores) / len(scores), "rows": rows, "llm_calls": llm.STATS["calls"] - calls0,
            "cost": llm.STATS["cost"] - cost0}


def show(r: dict, title: str = "") -> None:
    if title:
        ui.section(title)
    ui.table(["request", "rounds", "complete", "testable", "edge", "score", "judge says"], r["rows"])
    ui.step("Average", f"{r['score']:.2f}   ({r['llm_calls']} LLM calls, ${r['cost']:.4f})")


if __name__ == "__main__":
    show(run(critic_on=False), "critic OFF")
    show(run(critic_on=True), "critic ON")
