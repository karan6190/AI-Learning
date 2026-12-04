"""🤝 A2A, small and readable (Class 6): Agent Cards, agent servers, registry and client.

Same wire format as the A2A course, without the SDK, so every line is visible:

  * each agent is a web app serving its card at  GET /.well-known/agent-card.json
  * work is sent as JSON-RPC  POST /a2a/jsonrpc  {"method": "message/send", ...}
  * the reply is a Task with a status and Artifacts (here: the branch + summary)
  * the trace ID travels in message.metadata, so one trace covers every agent

To keep the class to ONE terminal, the agent servers run in-process: the client talks to them
through httpx's ASGI transport. It's real HTTP request/response handling, just without opening
ports. In production each agent would be its own service at its card's URL.
"""

from __future__ import annotations

import json
import secrets
import uuid
from pathlib import Path
from typing import Awaitable, Callable

import httpx
from fastapi import FastAPI, Header, HTTPException, Request

from devcrew import tracing

HERE = Path(__file__).parent
CARD_PATH = "/.well-known/agent-card.json"
RPC_PATH = "/a2a/jsonrpc"

Brain = Callable[[dict, dict], Awaitable[dict]]  # (data, metadata) -> artifact data


def load_cards(folder: str = "cards") -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((HERE / folder).glob("*.json"))]


# ---------------------------------------------------------------------------
# Identity: a stand-in for an OAuth server. Each agent gets its OWN credential.
# ---------------------------------------------------------------------------
_TOKENS: dict[str, str] = {}


def issue_token(agent_name: str) -> str:
    _TOKENS.setdefault(agent_name, secrets.token_urlsafe(16))
    return _TOKENS[agent_name]


# ---------------------------------------------------------------------------
# The agent server
# ---------------------------------------------------------------------------
def create_agent_app(card: dict, brain: Brain) -> FastAPI:
    app = FastAPI(title=card["name"])
    needs_auth = bool(card.get("securitySchemes"))

    @app.get(CARD_PATH)
    async def agent_card():
        return card

    @app.post(RPC_PATH)
    async def rpc(request: Request, authorization: str | None = Header(default=None)):
        if needs_auth and authorization != f"Bearer {issue_token(card['name'])}":
            raise HTTPException(401, "invalid or missing token for this agent")
        body = await request.json()
        if body.get("method") != "message/send":
            return {"jsonrpc": "2.0", "id": body.get("id"), "error": {"code": -32601, "message": "method not found"}}
        msg = body["params"]["message"]
        meta = msg.get("metadata", {})
        data = next((p["data"] for p in msg["parts"] if p.get("kind") == "data"), {})
        task_id = uuid.uuid4().hex[:8]
        with tracing.span(f"a2a:{card['name']}", trace_id=meta.get("trace_id"), parent_id=meta.get("parent_span"),
                          agent=card["name"], spec=data.get("spec", {}).get("id")) as sp:
            try:
                artifact = await brain(data, meta)
                state = "completed" if artifact.get("ok", True) else "failed"
            except Exception as e:  # report failure as a Task state, like A2A does
                artifact, state = {"ok": False, "error": f"{type(e).__name__}: {e}"}, "failed"
            sp["result"] = state
        return {"jsonrpc": "2.0", "id": body.get("id"), "result": {
            "kind": "task", "id": task_id, "status": {"state": state},
            "artifacts": [{"name": "result", "parts": [{"kind": "data", "data": artifact}]}]}}

    return app


# In-process "network": URL -> app
NETWORK: dict[str, FastAPI] = {}


def serve(card: dict, brain: Brain) -> None:
    NETWORK[card["url"]] = create_agent_app(card, brain)


def _client(url: str) -> httpx.AsyncClient:
    if url not in NETWORK:
        raise ConnectionError(f"no agent is listening at {url}")
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=NETWORK[url]), base_url=url, timeout=600)


# ---------------------------------------------------------------------------
# Client side: discovery + sending a task
# ---------------------------------------------------------------------------
async def fetch_card(url: str) -> dict:
    async with _client(url) as c:
        r = await c.get(CARD_PATH)
        r.raise_for_status()
        return r.json()


async def send_task(card: dict, data: dict, *, token: str | None) -> dict:
    """Send one A2A message/send request. Returns the Task (status + artifacts)."""
    trace_id, span_id = tracing.current()
    body = {"jsonrpc": "2.0", "id": uuid.uuid4().hex[:6], "method": "message/send", "params": {"message": {
        "role": "user", "messageId": uuid.uuid4().hex[:8],
        "parts": [{"kind": "data", "data": data}],
        "metadata": {"trace_id": trace_id, "parent_span": span_id}}}}
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with _client(card["url"]) as c:
        r = await c.post(RPC_PATH, json=body, headers=headers)
        if r.status_code == 401:
            return {"status": {"state": "rejected"}, "artifacts": [], "error": r.json().get("detail")}
        r.raise_for_status()
        return r.json()["result"]


def artifact_data(task: dict) -> dict:
    for a in task.get("artifacts", []):
        for p in a.get("parts", []):
            if p.get("kind") == "data":
                return p["data"]
    return {}
