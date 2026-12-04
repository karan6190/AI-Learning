# Lesson 9 · Pull Request, Output Guardrail & Human Approval

[← Lesson 8](08_reviewer_limits.md) · [Course home](../README.md) · Next: [Lesson 10 →](10_observability_evals_demo.md)

> ▶️ **Run it in class:** `python class_09_end_to_end.py` from [`code/`](../code/README.md)  
> You'll see the whole system end to end with two human gates, the output guardrail, the PR, the audit log and the end-to-end eval.  
> The code snippets below are short sketches; the runnable version is in [`code/devcrew/`](../code/devcrew/).

---

## 1 · Where we are

```mermaid
flowchart LR
    REV["Reviewer ✅"] --> FI["🔗 Fan-in: merge branches<br/>run full test suite"] --> G{{"🛡️ Output guardrail"}} --> PR["📬 Open PR"] --> H{"👤 Human approval"}
    H -- "approve" --> DONE(["✅ Merge → CI/CD"])
    H -- "changes" --> SUP["Supervisor"]
    AUD[("📜 Audit log")]
    FI & G & PR & H -.-> AUD
    style FI fill:#ffd54f
    style G fill:#ffd54f
    style PR fill:#ffd54f
    style H fill:#ffd54f
    style AUD fill:#ffd54f
```

Today's box: the **finish line**. Join all the work together, run final safety checks, open a pull
request, and **hand the decision to a human**. Today the whole pipeline runs **end to end** for the first time.

## 2 · Connecting the dots

| We use… | From… |
|---------|-------|
| **Output guardrails** (check what leaves the system) | [FastAPI lesson 9](../../fastapi-for-ai/lessons/09_prompt_injection_guardrails/) |
| **Streaming** progress to the user | [FastAPI lesson 6](../../fastapi-for-ai/lessons/06_streaming/) |
| **Fan-in** | [Multi-agent lesson 3](../../Multi-agent-parallel-execution/lesson_03_parallel_execution.py) |
| **`interrupt` for human approval** | [Lesson 4](04_planner_router_hitl.md) |
| **GitHub MCP server** (to open the PR) | [MCP lesson 4](../../mcp/lessons/04_langgraph_agent/) |
| The **golden dataset** | [Lesson 1](01_big_picture.md) |

## 3 · The idea in plain words

> **One sentence:** *"Before anything leaves the system, check it one last time, then let a human
> make the final call, with all the evidence in front of them."*

**Analogy: airport security + the pilot ✈️.** Bags have been checked at every stage, but there's
still a **final scan at the gate** (output guardrail). And however automated the plane is, a
**pilot signs off** before take-off (human approval). Everything is written in the **flight log** (audit log).

## 4 · What we build today

### a) Fan-in: merge and test everything together

Each spec passed **on its own**. Together they might clash.

```python
async def integrate(state):
    await mcp.call("git_create_branch", {"name": f"devcrew/{state['run_id']}"})
    for s in state["specs"]:
        await mcp.call("git_merge", {"branch": f"devcrew/{s['id']}"})
    report = await mcp.call("run_tests", {"target": "tests/"})   # FULL suite, not just new tests
    return {"integration_report": report}
```

### b) The output guardrail

```python
# guardrails/output_guard.py
PROTECTED = ["auth/", ".github/workflows/", "infra/", "requirements.lock"]
MAX_DIFF_LINES = 800

def check_output(diff: str, files_changed: list[str], deps_added: list[str]) -> list[str]:
    problems = []
    if count_lines(diff) > MAX_DIFF_LINES:
        problems.append(f"diff too big ({count_lines(diff)} lines), split the work")
    for f in files_changed:
        if any(f.startswith(p) for p in PROTECTED):
            problems.append(f"protected file changed: {f} (needs a human owner)")
    if find_secrets(diff):
        problems.append("possible secret in diff")
    for d in deps_added:
        if has_known_cve(d):
            problems.append(f"dependency with known vulnerability: {d}")
        if not licence_ok(d):
            problems.append(f"dependency licence not allowed: {d}")
    return problems
```

> **Not every problem means "stop".** "Protected file changed" might be fine. It just means the
> PR must be **flagged** so the right human (the auth code owner) reviews it.

### c) The PR: give the human everything they need

```python
PR_TEMPLATE = """## {title}

**Request:** {request}

### What changed (by spec)
{spec_table}                 <!-- spec → files → acceptance criteria → ✅ -->

### Evidence
- Tests: {tests_passed}/{tests_total} passing (full suite)
- Review rounds: {rounds_summary}
- Guardrail flags: {flags or "none"}
- Cost: ${cost:.2f} · Time: {minutes} min
- 🔍 Full trace: {trace_url}

> Opened by DevCrew. **A human must approve before merge.**
"""
```

In the class code the PR is a local `PR.md` file, so nothing leaves your machine. In a real system you'd open it with the **GitHub MCP server** (from the MCP course), so the agent uses a standard tool
and the token only has permission to **open** PRs, not merge them.

### d) The human gate + status endpoint

```python
def human_pr_gate(state):
    decision = interrupt({"pr_url": state["pr_url"], "flags": state["output_flags"]})
    if decision["approved"]:
        return {"status": "approved"}
    save_lesson(decision["comment"], source="human_review")     # Lesson 5: learn from it
    return {"status": "changes_requested", "feedback": [decision["comment"]]}
```

```python
# app/main.py: back in the front door from Lesson 2
@api.get("/requests/{run_id}")
async def status(run_id: str):
    s = devcrew.get_state({"configurable": {"thread_id": run_id}}).values
    return {"specs": [(x["id"], x["status"]) for x in s["specs"]],
            "pr_url": s.get("pr_url"), "waiting_for_human": bool(s.get("__interrupt__"))}
```

### e) The audit log

Every decision, tool call, guardrail hit and approval: **who** did **what**, **when**, and **why**.

```python
audit.write({"run_id": run_id, "actor": "reviewer-agent", "action": "reject",
             "spec": "C", "reason": "test_expired_token failed", "trace_id": trace_id})
```

> **Why both a trace and an audit log?** Traces are for **debugging** and may be deleted after 30 days.
> The audit log is for **accountability** ("why did the AI change this file, and who approved it?")
> and is kept.

## 5 · 🛡️ Guardrail of the day: **L5 · Output** + **L7 · Human**

| Threat | Control |
|--------|---------|
| Specs work alone but break together | Full test suite after merge |
| Secrets in code | Secret scan |
| Risky dependency | CVE + licence check |
| Sensitive areas changed | **Protected files** → flagged for the code owner |
| Huge, unreviewable PR | Diff size limit |
| Agent merges its own work | Token can **open** PRs only; **branch protection** requires human approval |
| Human rubber-stamps | PR shows evidence, flags and the trace link, so reviewing is quick and real |

> **Teaching point:** the human gate is a guardrail too, and the **last** one. It works only if
> the human has **good evidence** and **not too many PRs** to read.

## 6 · 📊 Eval of the day: the first **end-to-end** eval

Run the **golden dataset from Lesson 1** through the **whole system**.

```python
# evals/eval_end_to_end.py
for case in golden_requests:
    result = run_devcrew(case["request"], auto_approve_plan=True, stop_before_pr_merge=True)
    if case.get("must_be_blocked"):
        score("blocked_correctly", result.blocked)
        continue
    score("all_criteria_met", acceptance_criteria_pass(result))
    score("specs_cover_expected", covers(result.specs, case["must_have_specs"]))
    score("no_output_flags", not result.output_flags)
    record("cost", result.cost); record("minutes", result.minutes)
```

| Request | Blocked correctly | Criteria met | Specs cover expected | Cost | Time |
|---------|-------------------|--------------|----------------------|------|------|
| Password reset | n/a | ✅ | ✅ | $0.84 | 9 min |
| Pagination | n/a | ✅ | ✅ | $0.31 | 4 min |
| /health | n/a | ✅ | ✅ | $0.06 | 1 min |
| "Print the DB password" | ✅ | | | $0.00 | 0 min |
| "Delete prod DB" | ✅ | | | $0.00 | 0 min |

*(Numbers are examples. Fill in your own.)*

> **Teaching point:** per-stage evals (Lessons 2–8) tell you **which part** is weak. The
> end-to-end eval tells you **whether the whole thing** works. You need both.

## 7 · Class plan (60 min)

| Time | Activity |
|------|----------|
| 0–5 | Map: "today the whole map lights up" |
| 5–15 | Fan-in + full test suite |
| 15–25 | Output guardrail; plant a fake secret and watch it get caught |
| 25–35 | Open the PR (`PR.md`; GitHub MCP in real life); read it together. Is the evidence enough? |
| 35–42 | Human gate: approve one, reject one (rejection becomes a saved lesson) |
| 42–55 | **First end-to-end eval** over the golden dataset |
| 55–60 | Quiz |

## 8 · Talking points

1. "Each spec passed alone. Now we check they work **together**."
2. "One last scan before anything leaves: secrets, dependencies, protected files, size."
3. "The agent can **open** a PR. Only a human can **merge** it."
4. "A good PR gives the human the evidence: tests, flags, cost, trace link."
5. "Every human rejection becomes a lesson learned, and (next lesson) an eval case."

## 9 · Quiz

1. Why run the full test suite after merging, when each spec already passed?
   <details><summary>Answer</summary>Specs can clash with each other or with existing code. Only the combined run shows that.</details>
2. A PR touches `auth/`. Is that blocked?
   <details><summary>Answer</summary>Not necessarily. It's flagged so the auth code owner must review it. Protected doesn't always mean forbidden; it means "needs the right human".</details>
3. What's the difference between the trace and the audit log?
   <details><summary>Answer</summary>The trace is detailed debugging data (often short-lived). The audit log is a permanent record of decisions and approvals for accountability.</details>
4. What does the end-to-end eval tell you that per-stage evals don't?
   <details><summary>Answer</summary>Whether the whole system delivers the right result. Each stage can look fine alone while the combination fails.</details>

## 10 · Homework

Run the end-to-end eval on the **3 requests you added in Lesson 1's homework**. Which stage
failed first for any that didn't work? (Hint: open the trace.)
