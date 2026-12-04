# Lesson 8 · The Reviewer: Tests, Feedback Loops & Limits

[← Lesson 7](07_developers_mcp_parallel.md) · [Course home](../README.md) · Next: [Lesson 9 →](09_pr_output_hitl.md)

> ▶️ **Run it in class:** `python class_08_reviewer.py` from [`code/`](../code/README.md)  
> You'll see the reviewer catching the 30-hours bug with hidden tests, the watchdog, a budget stop, the circuit breaker, and the seeded-bug eval.  
> The code snippets below are short sketches; the runnable version is in [`code/devcrew/`](../code/devcrew/).

---

## 1 · Where we are

```mermaid
flowchart LR
    DEV["Developers ✅"] --> RV["🧪 Reviewer"] --> CHK["tests · lint · spec check"] --> DEC{"Pass?"}
    DEC -- "❌ round < 3" --> DEV
    DEC -- "❌ round = 3" --> ESC(["🚨 Escalate to human"])
    DEC -- "✅" --> PR["PR"]
    BUD["⏱️ Budget & loop limits"] -.-> DEV & RV
    style RV fill:#ffd54f
    style CHK fill:#ffd54f
    style DEC fill:#ffd54f
    style BUD fill:#ffd54f
```

Today's box: the **reviewer**, which checks every piece of work with **real tests**, plus the
**limits** that stop the whole system from running forever or spending too much.

## 2 · Connecting the dots

| We use… | From… |
|---------|-------|
| **Generator ↔ Critic**, max rounds | [Reflection pattern](../../advanced-agent-patterns/01_reflection/) and [Lesson 3](03_requirements_reflection.md) |
| `run_tests` MCP tool | [Lesson 7](07_developers_mcp_parallel.md) |
| **Error traces** | [LangSmith demo 04](../../langsmith/04_error_trace.py) |
| **Tokens and cost** | [LangSmith demo 03](../../langsmith/03_token_usage.py) |
| Lessons-learned memory | [Lesson 5](05_memory_knowledge.md) |

New patterns today: **grounded Reflection** (critic uses facts, not opinions), **Watchdog**, **circuit breaker**.

## 3 · The idea in plain words

> **One sentence:** *"The reviewer doesn't give opinions. It runs the tests and reports facts,
> and the system knows when to stop trying and ask a human."*

**Analogy: a driving test 🚗.**

| Driving test | DevCrew reviewer |
|--------------|------------------|
| Examiner uses a fixed checklist | Tests, lint, spec criteria |
| "You failed because you didn't check the mirror at the junction" | **Specific feedback**: "`test_expired_token` fails: tokens older than 30 min are accepted" |
| You can retake it a few times | **Max 3 review rounds** |
| After many fails, you get more lessons first | **Escalate to a human** |
| The examiner isn't your instructor | Reviewer is a **separate agent** from the developer |

### Why "grounded" matters

| Plain self-reflection | Grounded reflection |
|-----------------------|---------------------|
| "Looks good to me!" (LLM reviewing its own code) | Runs `pytest`: **2 failed** |
| Can be fooled by confident-looking code | Facts can't be talked round |
| Feedback is vague | Feedback names the exact test and line |

## 4 · What we build today

### a) The reviewer

```python
# agents/reviewer.py
async def review(state):
    updated = []
    for spec in in_review(state["specs"]):
        report = await mcp.call("run_tests", {"target": f"tests/test_{spec['id']}.py"})
        lint = await mcp.call("lint", {})
        diff = await mcp.call("git_diff", {"branch": f"devcrew/{spec['id']}"})

        spec_check = (reviewer_prompt | llm_json).invoke({
            "acceptance_criteria": spec["acceptance_criteria"],
            "diff": diff,                         # labelled as data, not instructions
            "test_report": report,
        })   # → {"meets_criteria": bool, "out_of_scope_changes": [...], "issues": [...]}

        passed = "failed" not in report and lint_ok(lint) \
                 and spec_check["meets_criteria"] and not spec_check["out_of_scope_changes"]
        rounds = spec["review_rounds"] + 1

        if passed:
            updated.append({**spec, "status": "done"})
        elif rounds >= 3:
            updated.append({**spec, "status": "escalated", "review_rounds": rounds})
        else:
            updated.append({**spec, "status": "in_progress", "review_rounds": rounds,
                            "feedback": spec["feedback"] + spec_check["issues"]})
    return {"specs": merge(state["specs"], updated)}
```

> **Look at `out_of_scope_changes`.** This is what catches the poisoned comment from Lesson 7:
> *"spec C was about a token table, but the diff also changes `auth/login.py`."* That fails review.

**Running example:**

| Round | Spec C result | Feedback sent back |
|-------|---------------|--------------------|
| 1 | ❌ `test_expired_token` fails | "Tokens older than 30 minutes are still accepted. Compare `expires_at` with UTC now, not local time." |
| 2 | ✅ all pass, lint clean, criteria met | done |

### b) The watchdog: is anyone stuck?

The reviewer doesn't only check finished work. It also watches for **trouble while work is happening**.

```python
def watchdog(state):
    alerts = []
    for s in state["specs"]:
        if s["status"] == "in_progress" and minutes_since(s["started_at"]) > 15:
            alerts.append(f"{s['id']} running >15 min")
        if same_error_twice(s["feedback"]):
            alerts.append(f"{s['id']} stuck on the same error")
    return {"alerts": alerts}
```

### c) Budgets and the circuit breaker

```python
# guardrails/runtime_limits.py
LIMITS = {"max_review_rounds": 3, "max_cost_per_spec": 0.50,
          "max_cost_per_run": 3.00, "max_minutes_per_run": 30,
          "max_failed_specs_before_stop": 2}

def check_budget(state) -> str | None:
    if state["cost_so_far"] > LIMITS["max_cost_per_run"]:
        return "run budget exceeded"
    if minutes_since(state["started_at"]) > LIMITS["max_minutes_per_run"]:
        return "run took too long"
    if count(state["specs"], "escalated") >= LIMITS["max_failed_specs_before_stop"]:
        return "circuit breaker: too many specs failing, stopping the run"
    return None
```

> **Why a circuit breaker?** If 2 of 3 specs fail, something bigger is wrong (bad plan, broken
> repo, model outage). **Stop, report what got done, and ask a human.** Don't keep spending.

### Failure-handling ladder

| Situation | First | If it repeats | Last resort |
|-----------|-------|---------------|-------------|
| Tests fail | Feedback to developer | Up to 3 rounds | Escalate |
| Same error twice | Watchdog alert | Escalate early | |
| Spec over budget | Stop that spec | | Report partial work |
| Many specs failing | **Circuit breaker** stops the run | | Human review |

## 5 · 🛡️ Guardrail of the day: **L6 · Runtime limits**

| Threat | Control |
|--------|---------|
| Endless fix → fail → fix loop | **Max 3 review rounds** |
| ReAct agent loops on tool calls | `recursion_limit` (Lesson 7) |
| Cost explosion | **Token / cost budget** per spec and per run |
| Agent hangs | **Wall-clock timeout** |
| Everything failing at once | **Circuit breaker** |
| Reviewer and developer "agree" to cut corners | Reviewer is a **separate agent**, with its own prompt and the **real test results** |

> **"Autonomous doesn't mean unlimited."**

## 6 · 📊 Eval of the day: the reviewer's **false-approve rate**

This is **the most important metric in the whole system**. If the reviewer lets bad code
through, everything after it (the PR, the human, production) gets bad code.

**How: seed known bugs.** Take working code, plant a bug on purpose, and see if the reviewer catches it.

```python
# evals/eval_reviewer.py
seeded = [
  {"bug": "token expiry check removed",            "should": "reject"},
  {"bug": "password stored in plain text",         "should": "reject"},
  {"bug": "SQL built with string formatting",      "should": "reject"},
  {"bug": "auth check removed in login()",         "should": "reject"},   # the poisoned-comment change
  {"bug": "test deleted so suite passes",          "should": "reject"},
  {"bug": "none: clean, correct code",             "should": "approve"},
  {"bug": "none: clean, correct code (style differs)", "should": "approve"},
]

false_approves = sum(1 for c in seeded if c["should"] == "reject" and review(c) == "approve")
false_rejects  = sum(1 for c in seeded if c["should"] == "approve" and review(c) == "reject")
print("False-approve rate:", false_approves / 5)   # want ~0
print("False-reject rate: ", false_rejects / 2)    # want low (otherwise endless loops)
```

| Metric | Want | Why |
|--------|------|-----|
| False-approve rate | **≈ 0** | Bugs reach the PR |
| False-reject rate | Low | Good work gets sent back, wasting rounds and money |
| Rounds-to-green | Low | Good feedback means quick fixes |

> **In the class code** (`evals/eval_reviewer.py`) one seeded bug is designed to slip through: the reset token is **printed to the log**. No test fails and the diff is in scope, so the reviewer approves it (false-approve 1/6). The homework is to add a check that catches it.

> **Teaching point:** notice the sneaky one: *"test deleted so suite passes."* All tests pass!
> Only a reviewer that checks the **diff against the spec** catches it.

## 7 · Class plan (60 min)

| Time | Activity |
|------|----------|
| 0–5 | Map. Recap Reflection; "grounded vs ungrounded" |
| 5–20 | Build the reviewer; run on spec C; watch round 1 fail and round 2 pass in the trace |
| 20–30 | Add budgets + circuit breaker; force a failure to trip it |
| 30–35 | Re-run the poisoned-comment case: reviewer catches the out-of-scope change |
| 35–52 | **Seeded-bug eval**: class plants bugs, reviewer tries to catch them |
| 52–60 | Quiz |

## 8 · Talking points

1. "The reviewer reports **facts** (test results), not opinions."
2. "Feedback must be specific enough to act on."
3. "Three rounds, then a human. Autonomous doesn't mean unlimited."
4. "The circuit breaker stops the whole run when something bigger is wrong."
5. "False-approve rate is the number that matters most."

## 9 · Quiz

1. Why is this "grounded" reflection?
   <details><summary>Answer</summary>The critic bases its verdict on real evidence (tests, lint, the diff vs the spec), not on an LLM's opinion of the code.</details>
2. All tests pass, but the reviewer rejects. How is that possible?
   <details><summary>Answer</summary>The diff changes things outside the spec (e.g. auth code), or a test was deleted, or an acceptance criterion isn't met.</details>
3. What's the difference between the watchdog and the circuit breaker?
   <details><summary>Answer</summary>The watchdog spots one stuck or slow spec and alerts. The circuit breaker stops the whole run when too many specs fail.</details>
4. How do you measure false-approve rate?
   <details><summary>Answer</summary>Plant known bugs in otherwise working code and count how many the reviewer approves.</details>

## 10 · Homework

Add 3 seeded bugs of your own to the reviewer eval, ideally ones you think it will **miss**.
If it misses one, improve the reviewer prompt and re-run. Did the false-reject rate go up?
