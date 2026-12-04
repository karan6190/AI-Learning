# Lesson 3 · Requirements Agent + Reflection

[← Lesson 2](02_front_door.md) · [Course home](../README.md) · Next: [Lesson 4 →](04_planner_router_hitl.md)

> ▶️ **Run it in class:** `python class_03_requirements.py` from [`code/`](../code/README.md)  
> You'll see the writer and critic loop on a real PRD, the schema guardrail, and LLM-as-judge with the critic off vs on.  
> The code snippets below are short sketches; the runnable version is in [`code/devcrew/`](../code/devcrew/).

---

## 1 · Where we are

```mermaid
flowchart LR
    FD["Front door ✅"] --> RA["📝 Requirements agent"] --> RC["🔍 PRD critic"]
    RC -- "gaps found" --> RA
    RC -- "PRD ok" --> PL["Planner"]
    style RA fill:#ffd54f
    style RC fill:#ffd54f
```

Today's box: turning a **one-line idea** into a **clear requirements doc (PRD)**.

## 2 · Connecting the dots

| We use… | From… |
|---------|-------|
| **Generator ↔ Critic** loop, stop conditions | [Reflection pattern](../../advanced-agent-patterns/01_reflection/) |
| Calling an LLM from Python | [FastAPI lesson 5](../../fastapi-for-ai/lessons/05_call_llm/) |
| **Push / pull prompts, versions** | [Prompt Hub demos 04–06](../../langsmith-evals-prompthub/) |
| **LLM-as-judge** | [Evals demo 02](../../langsmith-evals-prompthub/02_llm_as_judge.py) |

## 3 · The idea in plain words

> **One sentence:** *"Mistakes are cheapest to fix in the requirements, so we write a draft and
> then have a critic check it before anyone writes code."*

**Analogy: a writer and an editor ✍️.** The writer drafts quickly. The editor doesn't rewrite;
they say **exactly what's missing**: *"You never said what happens when the link expires."*
The writer fixes it. Two or three rounds, then it's done.

### Why requirements first?

| Mistake found in… | Cost to fix |
|-------------------|-------------|
| The PRD | Minutes |
| The plan | An hour |
| The code review | A whole run |
| Production | Users affected, rollback, incident |

## 4 · What we build today

```mermaid
flowchart LR
    REQ(["Clean request"]) --> GEN["📝 Writer<br/>(prompt v1 from Prompt Hub)"]
    GEN --> PRD["Draft PRD (JSON)"]
    PRD --> SCH{"🛡️ Schema check<br/>all sections present?"}
    SCH -- "no" --> GEN
    SCH -- "yes" --> CRIT["🔍 Critic<br/>checklist review"]
    CRIT -- "issues (round < 3)" --> GEN
    CRIT -- "approved, or round = 3" --> OUT(["PRD → planner"])
```

### a) A PRD has a fixed shape

```python
# agents/requirements.py
from pydantic import BaseModel

class PRD(BaseModel):
    title: str
    problem: str
    goals: list[str]
    user_stories: list[str]          # "As a user, I want… so that…"
    acceptance_criteria: list[str]   # "Given… when… then…"
    out_of_scope: list[str]
    open_questions: list[str]
```

### b) The writer pulls its prompt from Prompt Hub

```python
from langsmith import Client
client = Client()
writer_prompt = client.pull_prompt("devcrew-prd-writer")      # latest version
critic_prompt = client.pull_prompt("devcrew-prd-critic")

def write_prd(state):
    feedback = state.get("prd_feedback", [])
    prd = (writer_prompt | llm.with_structured_output(PRD)).invoke(
        {"request": state["request"], "feedback": "\n".join(feedback)})
    return {"prd": prd.model_dump()}
```

> **Why Prompt Hub?** When we improve the prompt in Lesson 10, we push **v2**, prove it's better
> with evals, and the app picks it up **without a code change**. And we can roll back.

### c) The critic uses a checklist, not vibes

```python
CRITIC_CHECKLIST = """
Check the PRD. For each item answer PASS or FAIL with a short reason:
1. Every user story has at least one acceptance criterion.
2. Every acceptance criterion is testable (has a number, state or clear yes/no).
3. Error cases are covered (wrong input, expired, not found).
4. Security is mentioned where users or data are involved.
5. Nothing in 'goals' contradicts 'out_of_scope'.
Return JSON: {"approved": bool, "issues": [str]}
"""

def critique_prd(state):
    verdict = (critic_prompt | llm_json).invoke({"prd": state["prd"]})
    rounds = state.get("prd_rounds", 0) + 1
    return {"prd_feedback": verdict["issues"], "prd_ok": verdict["approved"],
            "prd_rounds": rounds}

def after_critic(state):
    if state["prd_ok"] or state["prd_rounds"] >= 3:   # stop condition
        return "planner"
    return "requirements"
```

**Running example:** round 1 PRD for password reset misses *"what if the email isn't registered?"*.
The critic fails item 3. Round 2 adds *"Given an unknown email, when I request a reset, then I see
the same message (so attackers can't tell which emails exist)"*. Approved.

## 5 · 🛡️ Guardrail of the day: **structured output**

> If the LLM's output has to be **used by code**, force it into a **schema** and reject anything
> that doesn't fit.

| Check | Why |
|-------|-----|
| PRD must parse into the `PRD` model | No missing sections; the planner can rely on the fields |
| `acceptance_criteria` must not be empty | No criteria, no tests, no way to know we're done |
| Max 3 critic rounds | Stops endless polishing (more on limits in Lesson 8) |
| Request text goes in a **labelled block** in the prompt | The writer treats the user's text as **data to describe**, not orders to follow |

## 6 · 📊 Eval of the day: LLM-as-judge for PRDs

We can't unit-test "is this a good PRD?". So we use a **second LLM as a grader**, with a
**rubric**, over a **fixed dataset**.

```python
# evals/eval_prd.py
from langsmith import evaluate

RUBRIC = """Score the PRD from 1-5 on each:
- completeness (all user needs covered)
- testability (criteria can become tests)
- edge cases (errors, security)
Compare against the reference PRD. Return {"score": 1-5, "reason": "..."}"""

def prd_judge(run, example):
    verdict = judge_llm.invoke(RUBRIC + f"\nPRD: {run.outputs}\nReference: {example.outputs}")
    return {"key": "prd_quality", "score": verdict["score"] / 5}

evaluate(
    lambda inputs: run_requirements_only(inputs["request"]),
    data="devcrew-prd-golden",          # 5 requests + hand-written good PRDs
    evaluators=[prd_judge],
    experiment_prefix="prd-writer-v1",
)
```

**Then compare prompt versions** (exactly like [demo 03](../../langsmith-evals-prompthub/03_compare_two_prompts.py)):
run the same eval with the critic loop **off** vs **on**. Does reflection actually raise the score,
and how much extra cost does it add?

| Experiment | Avg score | Avg cost | Avg time |
|------------|-----------|----------|----------|
| Writer only | ? | ? | ? |
| Writer + critic | ? | ? | ? |

> **Teaching point:** reflection is not free. The eval tells us whether the quality gain is **worth** the extra calls.

## 7 · Class plan (60 min)

| Time | Activity |
|------|----------|
| 0–5 | Map + recap the Reflection pattern (writer and editor) |
| 5–15 | Define the PRD model; push both prompts to Prompt Hub |
| 15–30 | Build writer + critic + loop; watch the rounds in the LangSmith trace |
| 30–45 | Build the LLM-as-judge eval; run it |
| 45–55 | Compare "critic off" vs "critic on" in the LangSmith experiments view |
| 55–60 | Quiz |

## 8 · Talking points

1. "Errors are cheapest to fix in the requirements."
2. "The critic uses a **checklist**, so its feedback is specific and repeatable."
3. "Structured output is a guardrail: if code uses it, it must fit a schema."
4. "Prompts live in Prompt Hub, so we can version, compare and roll back."
5. "Reflection costs extra calls. Evals tell us if it's worth it."

## 9 · Quiz

1. Why does the critic return specific issues instead of a score?
   <details><summary>Answer</summary>The writer needs to know <i>what</i> to fix. "6/10" gives it nothing to act on.</details>
2. What are the two stop conditions in the loop?
   <details><summary>Answer</summary>The critic approves, or we hit the max of 3 rounds.</details>
3. Why store prompts in Prompt Hub instead of in the code?
   <details><summary>Answer</summary>Versioning, comparing versions with evals, and switching or rolling back without redeploying.</details>
4. What three things does an LLM-as-judge eval need?
   <details><summary>Answer</summary>A dataset (inputs + reference outputs), a judge model, and a clear rubric.</details>

## 10 · Homework

Add a 6th checklist item to the critic (for example *"every criterion names who the user is"*).
Push it as **critic v2**. Run the eval for v1 and v2. Which is better? Write down the scores.
