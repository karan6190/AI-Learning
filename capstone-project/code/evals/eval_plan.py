"""📊 Class 4 eval: is the plan complete and correctly sized?

    traceability     every PRD acceptance criterion is covered by >= 1 spec (plain counting, no AI)
    right skills     the specs need the skills we expected (catches a plan that misread the PRD)
    router accuracy  the complexity classifier vs human labels (router_labels.json)
"""

from devcrew import ui
from devcrew.agents.planner import classify_complexity, run_planning
from devcrew.agents.requirements import run_requirements
from devcrew.agents.supervisor import pick_skill
from evals import load


def traceability(prd: dict, specs: list[dict]) -> float:
    total = set(range(len(prd["acceptance_criteria"])))
    covered = {i for s in specs for i in s.get("covers_criteria", [])}
    return len(covered & total) / len(total) if total else 0.0


def run_plans(prompt_version: str | None = None) -> dict:
    rows, trace_scores, skill_scores = [], [], []
    for case in [c for c in load("golden_requests.json") if not c["must_be_blocked"]]:
        prd, _ = run_requirements(case["request"], version=prompt_version)
        specs, rounds = run_planning(prd)
        t = traceability(prd, specs)
        skills = {pick_skill(s) for s in specs}
        expected = set(case["expected_skills"])
        skill_ok = expected <= skills
        trace_scores.append(t)
        skill_scores.append(1.0 if skill_ok else 0.0)
        rows.append([case["id"], len(specs), rounds, f"{t:.0%}", ",".join(sorted(skills)),
                     "✅" if skill_ok else f"❌ missing {','.join(sorted(expected - skills))}"])
    return {"traceability": sum(trace_scores) / len(trace_scores),
            "right_skills": sum(skill_scores) / len(skill_scores), "rows": rows}


def run_router() -> dict:
    rows, correct = [], 0
    for case in load("router_labels.json"):
        got = classify_complexity(case["title"])
        correct += got == case["label"]
        rows.append([case["title"][:52], case["label"], got, "✅" if got == case["label"] else "❌"])
    return {"router_accuracy": correct / len(rows), "rows": rows}


def run(prompt_version: str | None = None) -> dict:
    p, r = run_plans(prompt_version), run_router()
    return {"traceability": p["traceability"], "right_skills": p["right_skills"],
            "router_accuracy": r["router_accuracy"], "plan_rows": p["rows"], "router_rows": r["rows"]}


def show(res: dict) -> None:
    ui.section("Eval 1+2: traceability and skills, per golden request")
    ui.table(["request", "specs", "plan rounds", "traceability", "skills needed", "expected skills?"], res["plan_rows"])
    ui.section("Eval 3: router accuracy vs human labels")
    ui.table(["spec title", "human", "router", "match"], res["router_rows"])
    print()
    ui.step("Traceability", f"{res['traceability']:.0%}")
    ui.step("Right skills", f"{res['right_skills']:.0%}")
    ui.step("Router", f"{res['router_accuracy']:.0%} accurate")


if __name__ == "__main__":
    show(run())
