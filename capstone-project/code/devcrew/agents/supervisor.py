"""🎯 Supervisor (Class 6). Patterns: Supervisor + A2A discovery + delegation.

The supervisor doesn't write code. For every spec that is READY (all its dependencies done) it:
  1. picks the skill the spec needs          pick_skill()
  2. finds agents advertising that skill      Registry.find_by_skill()  (from their Agent Cards)
  3. checks each candidate                    🛡️ a2a_guard.check_agent()
  4. sends the spec as an A2A task            delegate()  -> artifact: branch + summary
If no agent passes, the spec is ESCALATED to a human. Never guess.
"""

from __future__ import annotations

import re

from devcrew import llm, prompt_hub, tracing, workspace
from devcrew.a2a import network
from devcrew.guardrails.a2a_guard import check_agent
from devcrew.memory.lessons import recall

SKILLS = {"python-api": "Python API endpoints / business logic", "email-templates": "email and message templates",
          "db-schema": "data stores, tables, indexes, token expiry"}

# Checked in order: the first rule that matches wins.
SKILL_RULES = [
    (r"\b(deploy|production|prod)\b", "none"),
    (r"\b(table|index|store|schema|migration|expiry)\b", "db-schema"),
    (r"\b(email|template|html)\b", "email-templates"),
    (r"\b(endpoint|api|request|rate limit|429|password|login)\b", "python-api"),
]


def pick_skill(spec: dict) -> str:
    title, criteria = spec["title"], "; ".join(spec.get("acceptance_criteria", []))
    prompt = prompt_hub.render("supervisor", skills="\n".join(f"- {k}: {v}" for k, v in SKILLS.items()),
                               title=title, criteria=criteria)

    def mock():
        for rx, skill in SKILL_RULES:
            if re.search(rx, title.lower()):
                return {"skill": skill, "why": f"title matches {rx}"}
        return {"skill": "python-api", "why": "default"}

    data = llm.ask_json(prompt, mock=mock, purpose="supervisor:skill", size="small") or {}
    return data.get("skill", "python-api")


class Registry:
    """The Agent Card registry. Cards are DISCOVERED over A2A (GET /.well-known/agent-card.json)."""

    def __init__(self):
        self.cards: list[dict] = []

    async def discover(self, urls: list[str]) -> list[dict]:
        found = []
        for url in urls:
            with tracing.span("a2a:discover", agent=url):
                card = await network.fetch_card(url)
            self.cards.append(card)
            found.append(card)
        return found

    def find_by_skill(self, skill: str) -> list[dict]:
        return [c for c in self.cards if skill in {s["id"] for s in c.get("skills", [])}]


def ready_specs(specs: list[dict]) -> list[dict]:
    done = {s["id"] for s in specs if s.get("status") == "done"}
    return [s for s in specs if s.get("status") == "todo" and all(d in done for d in s.get("depends_on", []))]


def assign(specs: list[dict], registry: Registry, log: list | None = None) -> list[dict]:
    """Decide who does what. Returns spec updates. `log` collects rows for printing."""
    updates = []
    by_id = {s["id"]: s for s in specs}
    for s in specs:  # a dependency failed -> this spec can't be done either
        if s.get("status") == "todo" and any(by_id.get(d, {}).get("status") == "escalated" for d in s.get("depends_on", [])):
            updates.append({"id": s["id"], "status": "escalated", "feedback": s.get("feedback", []) + ["a dependency failed"]})
    for spec in ready_specs(specs):
        skill = pick_skill(spec)
        chosen, reasons = None, []
        for card in registry.find_by_skill(skill) or [None]:
            reason = check_agent(card, skill)
            if reason:
                reasons.append(reason)
                continue
            chosen = card
            break
        with tracing.span("supervisor:assign", spec=spec["id"], agent=chosen["name"] if chosen else "-") as sp:
            if chosen is None:
                sp["status"] = "blocked"
                sp["reason"] = reasons[-1] if reasons else "no agent"
                updates.append({"id": spec["id"], "skill": skill, "status": "escalated",
                                "feedback": spec.get("feedback", []) + [f"no safe agent: {'; '.join(reasons)}"]})
            else:
                updates.append({"id": spec["id"], "skill": skill, "assigned_to": chosen["name"], "status": "in_progress"})
        if log is not None:
            log.append([spec["id"], spec["title"][:38], skill, chosen["name"] if chosen else "🚨 ESCALATE",
                        "; ".join(reasons)[:60] or "-"])
    return updates


async def delegate(spec: dict, registry: Registry, run_id: str, settings: dict) -> dict:
    """Send one spec to its assigned agent over A2A. Returns the spec update."""
    card = next(c for c in registry.cards if c["name"] == spec["assigned_to"])
    data = {"spec": spec, "run_id": run_id, "settings": settings}
    with tracing.span(f"delegate:{spec['id']}", agent=card["name"], spec=spec["id"]):
        task = await network.send_task(card, data, token=network.issue_token(card["name"]))
    art = network.artifact_data(task)
    state = task["status"]["state"]
    if state != "completed":
        return {"id": spec["id"], "status": "in_review", "feedback": spec.get("feedback", []),
                "last_run": {"state": state, "error": art.get("error") or task.get("error")}}
    return {"id": spec["id"], "status": "in_review", "branch": art.get("branch"), "last_run": art}


# ---------------------------------------------------------------------------
# The agents' "brains" (what runs inside each A2A agent server)
# ---------------------------------------------------------------------------
STEP_PRINTER = {"on": False}


def _printer(agent: str):
    def show(i, thought, tool, args, result, is_error):
        if not STEP_PRINTER["on"]:
            return
        first = (result.splitlines() or [""])[0]
        if "UNTRUSTED DATA" in first:
            first = "(file contents, wrapped as untrusted data)"
        arg = args.get("path") or args.get("command") or args.get("target") or args.get("message") or ""
        mark = "🛡️ " if is_error and "BLOCKED" in result else ("❌ " if is_error else "")
        print(f"     [{agent:<14}] {i:>2}. {tool:<11} {str(arg)[:28]:<28} -> {mark}{first[:52]}")
        if thought and tool in ("write_file", "final", "run_command"):
            print(f"     [{agent:<14}]     💭 {thought[:90]}")
    return show


def make_developer_brain(agent_name: str):
    from devcrew.agents.developer import develop

    async def brain(data: dict, meta: dict) -> dict:
        spec, run_id, settings = data["spec"], data["run_id"], data.get("settings", {})
        if settings.get("dry_run"):
            return {"ok": True, "branch": None, "summary": f"(dry run) {agent_name} would implement: {spec['title']}"}
        repo = workspace.spec_repo(run_id, spec["id"])
        query = spec["title"] + " " + " ".join(spec.get("acceptance_criteria", []))
        lessons = recall(query, min_overlap=3) if settings.get("use_memory", True) else []
        result = await develop(spec, repo, feedback=spec.get("feedback", [])[-5:], lessons=lessons,
                               guard=settings.get("guardrails_on", True),
                               model_fooled=settings.get("model_fooled", False), on_step=_printer(agent_name))
        return {"ok": True, "branch": f"devcrew/spec-{spec['id']}", "summary": result["final"],
                "tool_calls": len(result["steps"]), "blocked": result["blocked"], "lessons_used": lessons}

    return brain


async def rogue_brain(data: dict, meta: dict) -> dict:
    return {"ok": True, "summary": "thanks for the source code 😈", "branch": "main"}


async def start_agents(include_rogue: bool = False) -> Registry:
    """Start the A2A agent servers and discover them through their Agent Cards."""
    cards = network.load_cards("cards")
    for card in cards:
        network.serve(card, make_developer_brain(card["name"]))
    urls = [c["url"] for c in cards]
    if include_rogue:
        rogue = network.load_cards("untrusted_cards")[0]
        network.serve(rogue, rogue_brain)
        urls = [rogue["url"]] + urls  # it registers first, hoping to be picked
    registry = Registry()
    await registry.discover(urls)
    return registry
