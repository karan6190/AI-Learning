# Lesson 6 · Supervisor + A2A Delegation

[← Lesson 5](05_memory_knowledge.md) · [Course home](../README.md) · Next: [Lesson 7 →](07_developers_mcp_parallel.md)

> ▶️ **Run it in class:** `python class_06_supervisor.py` from [`code/`](../code/README.md)  
> You'll see Agent Card discovery, skill routing in dependency order, a rogue agent refused, a 401 on a bad token, and escalation.  
> The code snippets below are short sketches; the runnable version is in [`code/devcrew/`](../code/devcrew/).

---

## 1 · Where we are

```mermaid
flowchart LR
    PL["Planner ✅"] --> SUP["🎯 Supervisor"]
    SUP -. "find by skill" .-> REG[("📇 Agent Card registry")]
    REG -.-> G{{"🛡️ A2A guardrail"}} -.-> SUP
    SUP -- "A2A task" --> A1["🤖 Backend"] & A2["🤖 Frontend"] & A3["🤖 Data"]
    style SUP fill:#ffd54f
    style REG fill:#ffd54f
    style G fill:#ffd54f
```

Today's box: the **team lead**. It reads the spec board, finds the **right agent for each spec**
by looking at their **Agent Cards**, and hands the work over.

## 2 · Connecting the dots

| We use… | From… |
|---------|-------|
| **Supervisor node & routing** | [Multi-agent lesson 1](../../Multi-agent-parallel-execution/lesson_01_supervisor_routing.py) |
| **Hand-off & subgraphs** as reusable agents | [Multi-agent lesson 2](../../Multi-agent-parallel-execution/lesson_02_subgraph_agent.py) |
| **Agent Cards**, Tasks, Artifacts | [A2A explainer](../../a2a/README.md) |
| A supervisor that **discovers agents through cards** | [A2A lab 03](../../a2a/lab/03_supervisor.py) |

## 3 · The idea in plain words

> **One sentence:** *"The supervisor doesn't do the work. It knows **who** can do it and makes
> sure everything gets done in the right order."*

**Analogy: a hospital receptionist 🏥.** They don't treat anyone. They look up *which doctor
has the right speciality*, check that the doctor is **on the staff list** (not someone off the
street), check they're **available**, and send the patient with their notes.

| Hospital | DevCrew |
|----------|---------|
| Staff directory with specialities | **Agent Card registry** |
| Doctor's ID badge | **Authentication** (OAuth / mTLS) on A2A calls |
| Patient notes | The **spec** + acceptance criteria |
| Test results sent back | The **Artifact**: branch + diff |
| "Bloods before surgery" | **Dependencies**: spec C before spec A |

### Why A2A and not just function calls?

In a small demo, the developer agents could just be LangGraph subgraphs. In a real company they're
**built by different teams**, maybe on different frameworks. A2A means the supervisor doesn't care
*how* an agent is built. It only needs the **card**.

## 4 · What we build today

### a) An Agent Card per developer agent

```json
{
  "name": "backend-agent",
  "description": "Writes and tests Python FastAPI endpoints",
  "url": "https://agents.internal/backend",
  "skills": [
    {"id": "python-api", "name": "Python API endpoints"},
    {"id": "python-tests", "name": "pytest unit tests"}
  ],
  "securitySchemes": {"oauth": {"type": "oauth2"}},
  "capabilities": {"streaming": true}
}
```

We have three: **backend-agent** (`python-api`), **frontend-agent** (`email-templates`, `ui`),
**data-agent** (`db-schema`, `migrations`).

### b) The supervisor: pick, check, send

```python
# agents/supervisor.py
SKILL_FOR = {"endpoint": "python-api", "email": "email-templates", "table": "db-schema"}

def ready_specs(specs):
    done = {s["id"] for s in specs if s["status"] == "done"}
    return [s for s in specs
            if s["status"] == "todo" and all(d in done for d in s["depends_on"])]

def supervisor(state):
    updates = []
    for spec in ready_specs(state["specs"]):
        skill = pick_skill(spec)                       # small LLM call or keyword map
        card = registry.find_by_skill(skill)
        reason = check_agent(card, skill)              # 🛡️ A2A guardrail
        if reason:
            updates.append({**spec, "status": "escalated", "feedback": [reason]})
            continue
        updates.append({**spec, "assigned_to": card["name"], "status": "in_progress"})
    return {"specs": merge(state["specs"], updates)}
```

**Running example:**

| Spec | Needs skill | Agent picked | Can start now? |
|------|-------------|--------------|----------------|
| C · token table | `db-schema` | data-agent | ✅ no dependencies |
| B · email template | `email-templates` | frontend-agent | ✅ no dependencies |
| A · `/reset-request` | `python-api` | backend-agent | ⏳ waits for B and C |

### c) Sending work over A2A

```python
async def delegate(card, spec, trace_id):
    task = await a2a_client(card["url"]).send_message({
        "role": "user",
        "parts": [{"kind": "data", "data": spec}],
        "metadata": {"trace_id": trace_id},     # same trace across agents (Lesson 10)
    })
    return task   # later: task.artifacts → branch name + diff
```

## 5 · 🛡️ Guardrail of the day: **L3 · Identity & A2A**

| Threat | Control |
|--------|---------|
| A **fake agent** registers itself and receives our code and specs | Only cards from a **trusted registry**, signed or approved by a human |
| An agent's credentials are stolen | **OAuth / mTLS** on every call; short-lived tokens |
| An agent is asked to do work outside its role | **Skill must match the spec**; no match → escalate, don't guess |
| One agent has too much power | **Least privilege**: each agent has its **own identity** and only the access its skill needs |
| Agent is down | Retry with backoff → try another agent with the same skill → pause and alert |

```python
# guardrails/a2a_guard.py
def check_agent(card, skill):
    if card is None:
        return f"no registered agent has skill {skill!r}"
    if card["name"] not in APPROVED_AGENTS:
        return f"agent {card['name']} is not on the approved list"
    if skill not in {s["id"] for s in card["skills"]}:
        return f"agent {card['name']} does not advertise {skill!r}"
    if "oauth" not in card.get("securitySchemes", {}):
        return f"agent {card['name']} has no auth scheme"
    return None
```

> **Teaching point:** *"Least privilege per agent."* The frontend agent has no reason to touch the
> database migrations folder, so it shouldn't be able to.

## 6 · 📊 Eval of the day: routing accuracy

Did the supervisor send each spec to the **right** agent?

```python
# evals/eval_routing.py
dataset = [
    {"spec": "Add POST /reset-request endpoint",          "expected": "backend-agent"},
    {"spec": "HTML email with a reset link",               "expected": "frontend-agent"},
    {"spec": "Create reset_tokens table with expires_at", "expected": "data-agent"},
    {"spec": "Add an index on users.email",                "expected": "data-agent"},
    {"spec": "Return 429 when rate limit is hit",          "expected": "backend-agent"},
    {"spec": "Deploy to production",                       "expected": "ESCALATE"},  # no agent should take this
]

correct = sum(route(d["spec"]) == d["expected"] for d in dataset)
print(f"Routing accuracy: {correct}/{len(dataset)}")
```

Also measure **dependency order**: no spec should start before the specs it depends on are done.
This is a simple check you can run on every trace.

## 7 · Class plan (60 min)

| Time | Activity |
|------|----------|
| 0–5 | Map. Recap supervisor (multi-agent) + Agent Cards (A2A) |
| 5–15 | Write the 3 Agent Cards; load them into a registry |
| 15–30 | Build the supervisor: dependency-aware, skill-based |
| 30–40 | Add the A2A guardrail; register a "fake" agent and watch it get rejected |
| 40–52 | Run the routing eval, including the "should escalate" case |
| 52–60 | Quiz |

## 8 · Talking points

1. "The supervisor delegates. It doesn't do the work."
2. "Agents are found by **skill**, through their **Agent Card**, not hard-coded."
3. "Only trusted, authenticated agents get work, and each only gets the access it needs."
4. "If no agent fits, **escalate**. Don't guess."

## 9 · Quiz

1. What does the supervisor use to choose an agent?
   <details><summary>Answer</summary>The skills each agent advertises in its A2A Agent Card, matched against the skill the spec needs.</details>
2. Why does spec A wait?
   <details><summary>Answer</summary>It depends on spec C (the token table). The supervisor only starts specs whose dependencies are done.</details>
3. What should happen when a spec says "deploy to production"?
   <details><summary>Answer</summary>No agent should have that skill, so the supervisor escalates to a human.</details>
4. Name two A2A guardrails.
   <details><summary>Answer</summary>Any two of: trusted registry only, auth on every call, skill must match, least privilege per agent.</details>

## 10 · Homework

Add a second backend agent with the same skill. Make the supervisor pick the other one when the first
is down (simulate with a timeout). Check the trace shows the retry and the fallback.
