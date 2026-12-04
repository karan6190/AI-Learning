"""📊 Class 5 eval: is retrieval helping, and does it admit when it doesn't know?

    relevance   the expected document is among the sources
    trap        questions NOT covered by the standards get "Not covered" (no made-up rules)
    no lookup   small talk doesn't trigger a search at all
"""

from devcrew import ui
from devcrew.memory.standards_rag import NOT_COVERED, ask_standards
from evals import load


def run() -> dict:
    rows, correct = [], 0
    for case in load("rag_questions.json"):
        res = ask_standards(case["q"])
        exp = case["expected_doc"]
        if exp == "NOT COVERED":
            ok = res["answer"] == NOT_COVERED
        elif exp == "NO LOOKUP":
            ok = not res["sources"] and res["answer"] != NOT_COVERED
        else:
            ok = any(s.startswith(exp) for s in res["sources"])
        correct += ok
        rows.append([case["q"][:46], exp, ", ".join(res["sources"])[:44] or res["answer"][:44], "✅" if ok else "❌",
                     len([s for s in res["steps"] if s.startswith("try")])])
    return {"rag_accuracy": correct / len(rows), "rows": rows}


def show(r: dict) -> None:
    ui.table(["question", "expected", "got", "ok?", "tries"], r["rows"])
    ui.step("Accuracy", f"{r['rag_accuracy']:.0%}")


if __name__ == "__main__":
    show(run())
