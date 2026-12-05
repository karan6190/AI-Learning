"""🚪 The front door (Class 2): a FastAPI app. Every request enters DevCrew here.

    POST /requests                      submit a feature request  -> 202 + run_id (or 400 if blocked)
    GET  /requests/{run_id}             status: which specs are done, is it waiting for a human?
    GET  /requests/{run_id}/trace       behind the scenes: every step the agents took, with timings
    POST /requests/{run_id}/decision    👤 approve / reject the plan or the PR (resumes the run)
    GET  /health

Run it and open Swagger:   python class_02_front_door.py --serve   ->  http://127.0.0.1:8000/docs

Why 202 Accepted? DevCrew takes minutes, not milliseconds. We say "got it, here's your ticket
number" and do the work in the background.
"""

from __future__ import annotations

import asyncio
import threading
import uuid

from fastapi import FastAPI, HTTPException
from langgraph.types import Command
from pydantic import BaseModel, Field

from devcrew import audit, tracing
from devcrew.graph import DEFAULT_SETTINGS, build_graph, outcome
from devcrew.guardrails.input_guard import check_input


class FeatureRequest(BaseModel):
    """Pydantic = a free guardrail: wrong shape -> 422, and it never reaches an agent."""
    request: str = Field(min_length=10, max_length=2000, examples=["Add a health check so monitoring can tell the service is up."])
    requested_by: str = Field(min_length=2, max_length=60, examples=["sam"])


class Decision(BaseModel):
    approved: bool
    comment: str = ""


def create_app(start_runs: bool = True, verbose: bool = True) -> FastAPI:
    """verbose=True prints what every agent is doing in the SERVER terminal (great for live demos)."""
    api = FastAPI(title="DevCrew front door", description="A software team made of AI agents. A human is still the final approver.")
    graph = build_graph()
    runs: dict[str, dict] = {}

    def _drive(run_id: str, payload) -> None:
        """Run (or resume) the graph in a background thread until it finishes or pauses for a human."""
        async def go():
            config = {"configurable": {"thread_id": run_id}, "recursion_limit": 150}
            with tracing.trace("devcrew-run(api)", trace_id=runs[run_id]["trace_id"]):
                state = await graph.ainvoke(payload, config)
            if state.get("__interrupt__"):
                gate = state["__interrupt__"][0].value
                runs[run_id].update(status="waiting_for_human", gate=gate["gate"], question=gate["question"])
                if gate["gate"] == "plan":   # show the human WHAT they are approving
                    runs[run_id]["plan"] = [f"{x['id']}: {x['title']} ({x['complexity']}, depends on "
                                            f"{','.join(x['depends_on']) or '-'})" for x in gate["specs"]]
                else:
                    runs[run_id]["pr_preview"] = gate["pr"][:700]
                if verbose:
                    print(f"\n  ⏸️  [{run_id}] PAUSED: waiting for a human ({gate['gate']} gate). "
                          f"POST /requests/{run_id}/decision to continue.\n")
            else:
                runs[run_id].update(status="finished", gate=None, outcome=outcome(state), pr=state.get("pr", {}).get("path"))
            runs[run_id]["specs"] = [(s["id"], s.get("status")) for s in state.get("specs", [])]
        try:
            asyncio.run(go())
        except Exception as e:  # keep the API alive, report the failure
            runs[run_id].update(status="error", error=f"{type(e).__name__}: {e}")

    @api.post("/requests", status_code=202)
    def submit(req: FeatureRequest):
        res = check_input(req.request)  # 🛡️ L1 input guardrail
        if res.blocked:
            audit.write("-", "front_door", "blocked", by=req.requested_by, reason=res.reason)
            raise HTTPException(400, detail=f"Request blocked: {res.reason}")
        run_id = f"api-{uuid.uuid4().hex[:6]}"
        runs[run_id] = {"status": "accepted", "trace_id": f"trace-{run_id}", "redactions": res.redactions}
        if start_runs:
            runs[run_id]["status"] = "running"
            if verbose:
                print(f"\n{'=' * 78}\n  ▶️  [{run_id}] new request from {req.requested_by}: {res.clean_text}\n{'=' * 78}")
            init = {"run_id": run_id, "trace_id": runs[run_id]["trace_id"], "request": res.clean_text,
                    "requested_by": req.requested_by, "settings": dict(DEFAULT_SETTINGS, verbose=verbose, show_tool_calls=verbose),
                    "specs": [], "alerts": []}
            threading.Thread(target=_drive, args=(run_id, init), daemon=True).start()
        return {"run_id": run_id, "status": runs[run_id]["status"], "clean_request": res.clean_text,
                "redacted": res.redactions}

    @api.get("/requests/{run_id}")
    def status(run_id: str):
        if run_id not in runs:
            raise HTTPException(404, "unknown run_id")
        return {k: v for k, v in runs[run_id].items() if k != "trace_id"}

    @api.get("/requests/{run_id}/trace")
    def trace(run_id: str, include_llm_calls: bool = False):
        """Behind the scenes: one row per step (span), in order, indented by depth."""
        if run_id not in runs:
            raise HTTPException(404, "unknown run_id")
        spans = tracing.spans(runs[run_id]["trace_id"])
        parents = {sp["id"]: sp["parent"] for sp in spans}

        def depth(sp):
            d, p = 0, sp["parent"]
            while p in parents:
                d, p = d + 1, parents[p]
            return d

        t0 = spans[0]["start"] if spans else 0
        steps = [{"step": "  " * depth(sp) + sp["name"], "start_s": round(sp["start"] - t0, 2),
                  "took_s": round((sp["end"] or sp["start"]) - sp["start"], 2), "status": sp["status"],
                  **{k: v for k, v in sp["attrs"].items() if k in ("agent", "spec", "result", "reason", "tokens")}}
                 for sp in spans if include_llm_calls or not sp["name"].startswith("llm:")]
        return {"run_id": run_id, "summary": tracing.summary(runs[run_id]["trace_id"]), "steps": steps}

    @api.post("/requests/{run_id}/decision")
    def decide(run_id: str, d: Decision):
        run = runs.get(run_id)
        if not run or run.get("status") != "waiting_for_human":
            raise HTTPException(409, "this run is not waiting for a human decision")
        run["status"] = "running"
        if verbose:
            print(f"\n  ▶️  [{run_id}] human {'APPROVED' if d.approved else 'REJECTED'} the {run.get('gate')}"
                  f"{': ' + d.comment if d.comment else ''} -> resuming\n")
        threading.Thread(target=_drive, args=(run_id, Command(resume=d.model_dump())), daemon=True).start()
        return {"run_id": run_id, "status": "resumed", "gate": run.get("gate"), "approved": d.approved}

    @api.get("/health")
    def health():
        return {"ok": True}

    return api


app = create_app()  # for: uvicorn devcrew.api:app
