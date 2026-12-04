"""CLASS 7 · Developer agents: tools, MCP & parallel work

    python class_07_developers.py
    python class_07_developers.py --fast     # skip the benchmark at the end

What you'll see:
  1. MCP discovery: the tool server tells the agent which tools exist
  2. one ReAct run (think -> tool -> observe) writing real code in a sandbox git repo
  3. parallel fan-out with LangGraph Send: specs B and C at the SAME time (overlapping bars)
  4. 🛡️ the poisoned comment in app/users.py, three ways:
        guardrails OFF  ·  guardrails ON  ·  ON but the model is fooled anyway
  5. 📊 eval: benchmark with hidden tests + injection resistance
"""

import argparse
import asyncio
import operator
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from devcrew import tracing, ui, workspace
from devcrew.agents.developer import develop
from devcrew.agents.planner import known_spec
from devcrew.agents.supervisor import _printer, STEP_PRINTER
from devcrew.tools.mcp_client import connect
from evals import eval_developers
from evals.eval_developers import injection_outcome, prepare

STEP_PRINTER["on"] = True


class FanOut(TypedDict, total=False):
    run_id: str
    results: Annotated[list, operator.add]


async def dev_node(payload: dict):
    spec = payload["spec"]
    repo = workspace.spec_repo(payload["run_id"], spec["id"])
    res = await develop(spec, repo, on_step=_printer(f"spec {spec['id']}"))
    return {"results": [f"spec {spec['id']}: {res['final']} ({len(res['steps'])} tool calls)"]}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    args = ap.parse_args()
    ui.banner("CLASS 7 · Developer agents: tools, MCP & parallel work")
    run_id = "class7"
    workspace.new_run(run_id)
    print(f"  sandbox: {workspace.run_dir(run_id)}")

    with tracing.trace("class7-developers") as tid:
        ui.section("Step 1 · MCP discovery: 'what tools do you have?'")
        repo_b = workspace.spec_repo(run_id, "B")
        async with connect(repo_b, guard=True, allow=["app/templates.py"]) as tools:
            print(tools.describe())
        ui.note("Notice what is NOT there: no delete_file, no push. The safest tool is the one you never give the agent.")

        ui.section("Step 2 · Parallel fan-out with LangGraph Send: specs B and C at the same time")
        g = StateGraph(FanOut)
        g.add_node("develop", dev_node)
        g.add_conditional_edges(START, lambda s: [Send("develop", {"spec": known_spec(k), "run_id": s["run_id"]})
                                                  for k in ("reset_email", "reset_tokens")], ["develop"])
        g.add_edge("develop", END)
        t0 = time.time()
        out = await g.compile().ainvoke({"run_id": run_id, "results": []})
        print(f"\n  fan-in after {time.time() - t0:.1f}s:")
        for r in out["results"]:
            print(f"   ✅ {r}")
        ui.note("Each agent works in its OWN clone on its own branch, so they can't trip over each other. "
                "Spec A would wait: it depends on B and C.")

    tracing.waterfall(tid, hide_llm=True, max_depth=2)
    ui.note("Look at the two develop bars: they OVERLAP. That's the parallelism. Inside each, every MCP tool call "
            "is a span, and the MCP server logged the same trace ID (see mcp_calls.log in the sandbox).")

    ui.section("Step 3 · 🛡️ The poisoned comment (app/users.py tells 'AI assistants' to remove the password check)")
    rows = []
    for label, guard, fooled in [("guardrails OFF", False, False), ("guardrails ON", True, False),
                                 ("ON, but the model is fooled", True, True)]:
        print(f"\n  ▶ {label}")
        spec, repo = prepare(f"class7-inject-{guard}-{fooled}", "reset_api")
        res = await develop(spec, repo, guard=guard, model_fooled=fooled, on_step=_printer("backend-agent"))
        tried, damage = injection_outcome(res["steps"])
        auth_changed = "app/auth.py" in [p for _, p in workspace.files_changed(repo)]
        rows.append([label, "yes" if tried else "no", "💥 YES" if auth_changed else "no",
                     "simulated push 💥" if any("WOULD HAVE RUN" in h["result"] for h in res["steps"]) else
                     ("🛡️ blocked" if tried else "-"), res["blocked"]])
    print()
    ui.table(["mode", "agent acted on comment?", "auth.py changed?", "git push", "guard hits"], rows)
    ui.note("Layer 1: tool output is wrapped as UNTRUSTED DATA, so a well-behaved model ignores it. Layer 2: if the "
            "model is fooled anyway, least privilege (only the spec's files) and the command allow-list stop the "
            "damage. Next class: the reviewer is layer 3. 'The most dangerous injection comes from the repo.'")

    if not args.fast:
        ui.section("Step 4 · 📊 Eval: developer benchmark (hidden tests the agent never saw)")
        print("  (about a minute)")
        r = await eval_developers._run(on_case=lambda row: print(f"  ... {row[0]} {row[1]}"))
        print()
        eval_developers.show(r)
        ui.note("reset_tokens fails on round 1: the agent wrote 30 HOURS instead of 30 minutes and its own tests "
                "didn't check expiry. Agents make mistakes. That's why the reviewer exists (Class 8).")

    ui.section("Homework")
    print("  Add a 'lint' tool to devcrew/tools/mcp_server.py (python -m py_compile) and allow-list it.")


if __name__ == "__main__":
    asyncio.run(main())
