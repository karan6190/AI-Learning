"""CLASS 6 · Supervisor + A2A delegation

    python class_06_supervisor.py

What you'll see:
  1. three A2A agents start; the supervisor DISCOVERS them through their Agent Cards
     (plus a rogue agent that registers itself, hoping to get our code)
  2. the supervisor assigns specs by SKILL and by dependency order (C and B first, A waits)
  3. delegation as a real A2A JSON-RPC message/send (dry run: no code is written yet)
  4. 🛡️ identity guardrail: the rogue agent is refused; a stolen/missing token gets 401
  5. a spec no agent should take ("deploy to production") is ESCALATED, not guessed
  6. 📊 eval: routing accuracy
"""

import asyncio
import json

from devcrew import tracing, ui
from devcrew.a2a import network
from devcrew.agents.planner import known_spec
from devcrew.agents.supervisor import assign, delegate, start_agents
from evals import eval_routing


async def main():
    ui.banner("CLASS 6 · Supervisor + A2A delegation")
    with tracing.trace("class6-supervisor") as tid:
        ui.section("Step 1 · Discovery: GET /.well-known/agent-card.json from each agent")
        registry = await start_agents(include_rogue=True)
        ui.table(["agent", "url", "skills", "auth"],
                 [[c["name"], c["url"], ", ".join(s["id"] for s in c["skills"]), ", ".join(c.get("securitySchemes", {})) or "NONE"]
                  for c in registry.cards])
        card = await network.fetch_card("http://data-agent.local")
        short = {k: card[k] for k in ("name", "description", "url", "securitySchemes")}
        short["skills"] = [{"id": sk["id"], "description": sk["description"]} for sk in card["skills"]]
        ui.box("data-agent's Agent Card (as fetched over HTTP, shortened)",
               "\n".join(f'"{k}": {json.dumps(v)}' for k, v in short.items()))

        ui.section("Step 2 · The spec board from Class 4: who does what, in which order?")
        specs = [known_spec("reset_tokens"), known_spec("reset_email"), known_spec("reset_api")]
        round_no = 0
        while any(s["status"] in ("todo", "in_progress") for s in specs):
            round_no += 1
            log = []
            updates = assign(specs, registry, log)
            by_id = {u["id"]: u for u in updates}
            specs = [dict(s, **by_id.get(s["id"], {})) for s in specs]
            print(f"\n  supervisor round {round_no}:")
            if log:
                ui.table(["spec", "title", "skill", "agent", "refused candidates"], log)
            waiting = [s["id"] for s in specs if s["status"] == "todo"]
            if waiting:
                print(f"  ⏳ waiting for dependencies: {waiting}")

            ui.section(f"Step 3 · Delegate round {round_no} over A2A (dry run)")
            for s in [s for s in specs if s["status"] == "in_progress"]:
                if round_no == 1 and s["id"] == "C":
                    body = {"jsonrpc": "2.0", "method": "message/send", "params": {"message": {
                        "role": "user", "parts": [{"kind": "data", "data": {"spec": {"id": "C", "title": s["title"], "...": "..."}}}],
                        "metadata": {"trace_id": tid, "parent_span": "..."}}}}
                    ui.box("what goes over the wire: POST /a2a/jsonrpc", json.dumps(body, indent=1))
                upd = await delegate(s, registry, "class6", {"dry_run": True})
                print(f"  📨 {s['assigned_to']:<15} -> task {upd['last_run'] and 'completed'}: {upd['last_run'].get('summary')}")
                s.update(status="done")  # dry run: pretend it was built and reviewed

        ui.note("The supervisor delegates; it doesn't do the work. Agents are found by SKILL through their cards, "
                "not hard-coded. Spec A waited until B and C were done.")

        ui.section("Step 4 · 🛡️ Identity: a call without the right token")
        rogue_try = await network.send_task(card, {"spec": {"id": "X"}}, token="stolen-or-made-up-token")
        print(f"  data-agent with a wrong token -> {rogue_try['status']['state']}: {rogue_try.get('error')}")
        ui.note("Each agent has its OWN credential. The rogue agent was refused above because it isn't on the approved "
                "list and declares no auth. A card is a claim, not proof.")

        ui.section("Step 5 · A spec no agent should do")
        deploy = {"id": "D", "title": "Deploy the new version to production", "acceptance_criteria": [], "status": "todo",
                  "depends_on": []}
        log = []
        assign([deploy], registry, log)
        ui.table(["spec", "title", "skill", "agent", "reason"], log)
        ui.note("If no agent fits, ESCALATE to a human. Never guess.")

    tracing.waterfall(tid, hide_llm=True)

    ui.section("Step 6 · 📊 Eval: routing accuracy (evals/datasets/routing.json)")
    eval_routing.show(await eval_routing._run())

    ui.section("Homework")
    print("  Add a second data agent card (devcrew/a2a/cards/), approve it in guardrails/a2a_guard.py, and make")
    print("  the supervisor fall back to it when the first one is down.")


if __name__ == "__main__":
    asyncio.run(main())
