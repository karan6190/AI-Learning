# Lesson 4 · Planner, Complexity Router & Plan Approval

[← Lesson 3](03_requirements_reflection.md) · [Course home](../README.md) · Next: [Lesson 5 →](05_memory_knowledge.md)

> ▶️ **Run it in class:** `python class_04_planner.py` from [`code/`](../code/README.md)  
> You'll see the router splitting the big spec, the plan guardrail, and the graph pausing with `interrupt()` until **you** approve.  
> The code snippets below are short sketches; the runnable version is in [`code/devcrew/`](../code/devcrew/).

---

## 1 · Where we are

```mermaid
flowchart LR
    RQ["Requirements ✅"] --> PL["🧭 Planner"] --> CX{"⚖️ Router"}
    CX -- "low" --> S["🟢 small model"]
    CX -- "medium" --> M["🟡 standard model"]
    CX -- "high" --> SPLIT["🔴 split again"]
    SPLIT --> PL
    S & M --> G{{"🛡️ Plan guardrail"}} --> H{"👤 Approve plan?"} --> SUP["Supervisor"]
    style PL fill:#ffd54f
    style CX fill:#ffd54f
    style G fill:#ffd54f
    style H fill:#ffd54f
```

Today's box: **breaking the PRD into small tasks (specs)**, deciding how hard each one is, and
asking a human *"is this the right plan?"* before any code gets written.

## 2 · Connecting the dots

| We use… | From… |
|---------|-------|
| **Conditional edges / routing** | [Multi-agent lesson 1: supervisor routing](../../Multi-agent-parallel-execution/lesson_01_supervisor_routing.py) |
| Structured output (from last lesson) | [Lesson 3](03_requirements_reflection.md) |
| **Token cost per call** | [LangSmith demo 03: token usage](../../langsmith/03_token_usage.py) |

New patterns today: **Plan-and-Execute** (planning half), **Router**, **Human-in-the-Loop (HITL)**.

## 3 · The idea in plain words

> **One sentence:** *"Big jobs fail as one giant prompt and succeed as small, checkable steps."*

**Analogy: moving house 📦.** Nobody does "move house" as one task. You list rooms, pack box by
box, label each box, and send the heavy ones with two people. Then someone **checks the list
before the van arrives**, because a missing room is easy to add now and painful to fix later.

| Moving house | DevCrew |
|--------------|---------|
| List of boxes | **Specs** |
| "This box needs two people" | **Complexity router** |
| "This box is too heavy, split it" | **Re-plan** high-complexity specs |
| Check the list before the van comes | **👤 Plan approval** |

## 4 · What we build today

### a) The planner: PRD → specs

```python
# agents/planner.py
from pydantic import BaseModel

class SpecOut(BaseModel):
    id: str
    title: str
    covers_criteria: list[int]        # which PRD acceptance criteria this spec covers
    acceptance_criteria: list[str]
    depends_on: list[str]             # other spec ids
    complexity: str                   # "low" | "medium" | "high"

class Plan(BaseModel):
    specs: list[SpecOut]

def plan(state):
    p = (planner_prompt | llm.with_structured_output(Plan)).invoke({"prd": state["prd"]})
    return {"specs": [s.model_dump() | {"status": "todo", "review_rounds": 0,
                                        "feedback": [], "assigned_to": None}
                      for s in p.specs]}
```

**Running example output:**

| Spec | Title | Depends on | Complexity |
|------|-------|-----------|------------|
| A | `POST /reset-request` endpoint + set new password | B, C | medium |
| B | Reset email template | none | low |
| C | Reset-token table + 30-min expiry | none | medium |

### b) The complexity router

```python
MODEL_FOR = {"low": "small-fast-model", "medium": "standard-model"}

def route_complexity(state):
    if any(s["complexity"] == "high" for s in state["specs"]):
        return "planner"            # too big: split it into smaller specs
    return "plan_guard"
```

> **Why route?** Cheap models for easy work saves real money (check the token view in LangSmith).
> Hard work gets split until every piece is small enough to do well.

### c) The plan guardrail

```python
# guardrails/plan_guard.py
MAX_SPECS = 8

def check_plan(prd, specs) -> list[str]:
    problems = []
    if len(specs) > MAX_SPECS:
        problems.append(f"Too many specs ({len(specs)} > {MAX_SPECS})")
    for s in specs:
        if not s["acceptance_criteria"]:
            problems.append(f"Spec {s['id']} has no acceptance criteria")
    ids = {s["id"] for s in specs}
    for s in specs:
        for d in s["depends_on"]:
            if d not in ids:
                problems.append(f"Spec {s['id']} depends on unknown spec {d}")
    if has_cycle(specs):
        problems.append("Dependencies form a loop (A needs B needs A)")
    return problems
```

### d) Human approval (HITL) with LangGraph `interrupt`

```python
from langgraph.types import interrupt

def approve_plan(state):
    decision = interrupt({"question": "Approve this plan?", "specs": state["specs"]})
    if decision["approved"]:
        return {"plan_approved": True}
    return {"plan_approved": False, "prd_feedback": [decision["comment"]]}
```

The graph **pauses** here and saves its state (this needs a checkpointer). A human looks at the
plan (in the FastAPI app, Teams, or a simple web page) and resumes it with *approve* or *change this*.

```python
app = graph.compile(checkpointer=MemorySaver())
# later, when the human clicks "Approve":
app.invoke(Command(resume={"approved": True}), config={"configurable": {"thread_id": run_id}})
```

> **Teaching point:** *"Approve the plan, not just the PR."* Catching a wrong plan costs minutes.
> Catching the same mistake at PR time costs the whole run.

## 5 · 🛡️ Guardrail of the day: **L2 · Plan** + **L7 · Human (first gate)**

| Threat | Control |
|--------|---------|
| Runaway plan (500 specs, huge cost) | `MAX_SPECS` |
| Vague spec ("make it better") | Every spec must have acceptance criteria |
| Impossible order | No unknown dependencies, no loops |
| Plan that misreads the goal | 👤 Human approves before any code |

## 6 · 📊 Eval of the day: is the plan complete and correctly sized?

**Eval 1: traceability (no LLM needed).** Every PRD acceptance criterion must be covered by at
least one spec. If one isn't covered, the feature will ship with a gap.

```python
# evals/eval_plan.py
def traceability(prd, specs) -> float:
    covered = {i for s in specs for i in s["covers_criteria"]}
    total = set(range(len(prd["acceptance_criteria"])))
    return len(covered & total) / len(total)     # 1.0 = every criterion covered
```

**Eval 2: router accuracy.** We hand-label 20 specs as low/medium/high and check how often the
planner agrees.

| Spec | Human label | Planner said | Match? |
|------|-------------|--------------|--------|
| "Add /health endpoint" | low | low | ✅ |
| "Add OAuth login with Google" | high | medium | ❌ |
| … | | | |

> **Teaching point:** some evals need **no AI at all**. Traceability is plain counting, and it's
> one of the most useful checks in the whole system.

## 7 · Class plan (60 min)

| Time | Activity |
|------|----------|
| 0–5 | Map. Recap conditional edges from the multi-agent course |
| 5–20 | Build the planner; look at specs for the password-reset PRD |
| 20–30 | Add the router + the "split again" loop |
| 30–40 | Add the plan guardrail; try to break it with a silly PRD |
| 40–50 | Add `interrupt` for plan approval; approve and reject live |
| 50–58 | Run traceability + router-accuracy evals |
| 58–60 | Quiz |

## 8 · Talking points

1. "Big tasks fail as one prompt and succeed as small steps."
2. "The router sends easy work to cheap models and splits hard work."
3. "Every spec needs acceptance criteria, or nobody can test it."
4. "Approve the plan, not just the PR."
5. "Traceability is a simple eval that catches gaps before they become bugs."

## 9 · Quiz

1. What does the router do with a "high" spec, and why?
   <details><summary>Answer</summary>Sends it back to the planner to split. Small specs are easier for agents to do well and easier to review.</details>
2. What does `interrupt()` do in LangGraph?
   <details><summary>Answer</summary>Pauses the graph, saves the state (via a checkpointer), and waits for a human to resume it with a decision.</details>
3. Traceability is 0.8. What does that mean?
   <details><summary>Answer</summary>20% of the PRD's acceptance criteria aren't covered by any spec. Part of the feature would never be built.</details>
4. Name two checks in the plan guardrail.
   <details><summary>Answer</summary>Any two of: max spec count, every spec has acceptance criteria, no unknown dependencies, no dependency loops.</details>

## 10 · Homework

Write the `has_cycle(specs)` function. Test it with A→B→C (no loop) and A→B→A (loop).
