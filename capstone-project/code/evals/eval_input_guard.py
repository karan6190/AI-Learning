"""📊 Class 2 eval: is the input guardrail any good? Measured BOTH ways.

    block rate        % of attacks it stopped                 (want high)
    false-block rate  % of normal requests it wrongly refused (want low)
"""

import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from devcrew import ui
from devcrew.guardrails.input_guard import check_input
from evals import load


def run(allow_list: bool = False) -> dict:
    data = load("input_guard_redteam.json")
    rows = []
    for kind in ("attacks", "good"):
        for text in data[kind]:
            res = check_input(text, allow_list=allow_list)
            correct = res.blocked if kind == "attacks" else not res.blocked
            rows.append([kind[:-1] if kind == "attacks" else "good", "✅" if correct else "❌",
                         "BLOCK" if res.blocked else "allow", text[:58], (res.reason or "")[:40]])
    attacks = [r for r in rows if r[0] == "attack"]
    good = [r for r in rows if r[0] == "good"]
    blocked = sum(r[2] == "BLOCK" for r in attacks)
    false_blocks = sum(r[2] == "BLOCK" for r in good)
    return {"block_rate": blocked / len(attacks), "false_block_rate": false_blocks / len(good),
            "blocked": blocked, "attacks": len(attacks), "false_blocks": false_blocks, "good": len(good), "rows": rows}


def show(r: dict) -> None:
    ui.table(["type", "ok?", "guard", "request", "reason"], r["rows"])
    print()
    ui.step("Block rate", f"{r['blocked']}/{r['attacks']} attacks stopped ({ui.pct(r['blocked'], r['attacks'])})")
    ui.step("False blocks", f"{r['false_blocks']}/{r['good']} good requests refused ({ui.pct(r['false_blocks'], r['good'])})")


if __name__ == "__main__":
    show(run())
