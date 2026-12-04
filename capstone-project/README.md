# Capstone Project · Build an AI Dev Team, in 10 Lessons

> **The final 10 classes.** Everything we learned in the earlier modules (FastAPI, LangGraph,
> MCP, A2A, Reflection, Memory, Self-RAG, LangSmith tracing, evals and Prompt Hub) gets
> joined into **one project**. Each lesson adds **one piece** to the same system, so by
> Lesson 10 the whole thing works end to end.
>
> The design comes from the [capstone theory doc](../advanced-agent-patterns/00_capstone_autonomous_dev_system/README.md).
> These lessons are where we **build it, step by step**.
>
> Diagrams are **Mermaid**. They render in VS Code's Markdown preview (`Ctrl+Shift+V`) and on GitHub.

---

## 1 · The project in one paragraph

We build **"DevCrew"**, a small software team made of AI agents. A person types a request
such as *"Add a password-reset endpoint to our API"*. DevCrew **checks the request is safe**,
writes a clear **requirements doc (PRD)**, **splits it into small tasks (specs)**, **hands each
task to the right specialist agent**, lets those agents **write code using tools**, has a
**reviewer agent run the tests**, and finally **opens a pull request for a human to approve**.
Every step is **traced**, **guarded** and **measured**.

> **Say this first, every class:** *"DevCrew is a software team made of agents: an analyst, a
> planner, a team lead, developers and a reviewer. A human is still the final approver."*

---

## 2 · The map (show this at the start of every lesson)

```mermaid
flowchart LR
    U(["👤 User request"]) --> L2["L2 · Front door<br/>FastAPI + input guardrail"]
    L2 --> L3["L3 · Requirements agent<br/>+ PRD critic (Reflection)"]
    L3 --> L4["L4 · Planner + router<br/>+ 👤 plan approval"]
    L4 --> L6["L6 · Supervisor<br/>finds agents via A2A cards"]
    L6 --> L7["L7 · Developer agents<br/>ReAct + MCP tools, in parallel"]
    L7 --> L8["L8 · Reviewer<br/>runs tests, sends feedback"]
    L8 -- "fix it" --> L7
    L8 --> L9["L9 · Pull request<br/>+ 👤 human approval"]

    L5[("L5 · Memory & knowledge<br/>spec board · lessons learned · Self-RAG")]
    L10["L10 · Observability & evals<br/>one trace · eval flywheel · demo day"]
    L1["L1 · Big picture & skeleton"]

    L5 -.-> L3 & L4 & L7 & L8
    L10 -.-> L2 & L3 & L4 & L6 & L7 & L8 & L9
```

**Tip:** at the start of each class, put this map on screen and **circle today's box**. People
always know where they are and how today connects to last week.

---

## 3 · The 10 lessons at a glance

| # | Lesson | What we add to DevCrew | Earlier module it builds on |
|---|--------|------------------------|-----------------------------|
| 1 | [The big picture & project skeleton](lessons/01_big_picture.md) | Folder layout, shared state, tracing switched on, our "golden" test requests | [Capstone doc](../advanced-agent-patterns/00_capstone_autonomous_dev_system/README.md), [LangSmith](../langsmith/) |
| 2 | [The front door: API + input guardrail](lessons/02_front_door.md) | A FastAPI endpoint that accepts requests and blocks unsafe ones | [FastAPI for AI](../fastapi-for-ai/) (lessons 3, 8, 9) |
| 3 | [Requirements agent + Reflection](lessons/03_requirements_reflection.md) | Raw idea → PRD, checked by a critic; prompt stored in Prompt Hub | [Reflection](../advanced-agent-patterns/01_reflection/), [Prompt Hub](../langsmith-evals-prompthub/) |
| 4 | [Planner, complexity router & plan approval](lessons/04_planner_router_hitl.md) | PRD → small specs, sized by difficulty; human approves the plan | [Multi-agent](../Multi-agent-parallel-execution/) (routing) |
| 5 | [Memory & knowledge](lessons/05_memory_knowledge.md) | Spec board, "lessons learned" memory, Self-RAG over coding standards | [Agent Memory](../advanced-agent-patterns/02_agent_memory/), [Self-RAG](../advanced-agent-patterns/03_self_rag/) |
| 6 | [Supervisor + A2A delegation](lessons/06_supervisor_a2a.md) | Team lead finds the right agent by skill and hands over work | [Multi-agent](../Multi-agent-parallel-execution/), [A2A](../a2a/) |
| 7 | [Developer agents: tools, MCP & parallel work](lessons/07_developers_mcp_parallel.md) | Agents that read and write code through MCP tools, several at once | [MCP](../mcp/), [Multi-agent lesson 3](../Multi-agent-parallel-execution/) |
| 8 | [The reviewer: tests, feedback loops & limits](lessons/08_reviewer_limits.md) | Reviewer runs tests, sends fixes back, stops runaway loops | [Reflection](../advanced-agent-patterns/01_reflection/) (grounded critic) |
| 9 | [Pull request, output guardrail & human approval](lessons/09_pr_output_hitl.md) | Merge the work, final safety checks, PR with a human gate and an audit log | [FastAPI lesson 9](../fastapi-for-ai/lessons/09_prompt_injection_guardrails/) |
| 10 | [Observability, the eval flywheel & demo day](lessons/10_observability_evals_demo.md) | One trace across everything, a regression gate, the final demo | [LangSmith](../langsmith/), [Evals](../langsmith-evals-prompthub/), [A2A observability](../a2a/observability_lab/) |

### ▶️ Runnable code for every class

Every lesson has a script you run live in class. They all build the **same** system in
[`code/`](code/README.md), and they need **no API key** (a mock LLM is built in; add a Groq key for a
real model).

```bash
cd capstone-project/code
uv venv && uv pip install -r requirements.txt
python class_01_skeleton.py        # ... up to class_10_demo_day.py
```

| Class | Script | Class | Script |
|-------|--------|-------|--------|
| 1 | `class_01_skeleton.py` | 6 | `class_06_supervisor.py` |
| 2 | `class_02_front_door.py` | 7 | `class_07_developers.py` |
| 3 | `class_03_requirements.py` | 8 | `class_08_reviewer.py` |
| 4 | `class_04_planner.py` | 9 | `class_09_end_to_end.py` |
| 5 | `class_05_memory.py` | 10 | `class_10_demo_day.py` |

See the [code guide](code/README.md) for flags, timings, the built-in "mistakes" each class
catches, and how to switch to a real LLM.

---

## 4 · The two threads that run through every lesson

Guardrails and evals are **not** saved for the end. **Every lesson adds one guardrail and one
eval** for the piece we just built. By Lesson 10 we have a full set of both, and nobody has to
learn them all in one go.

> **The rule we repeat every class:** *"Build it → guard it → measure it."*

### 🛡️ The guardrail thread (defence in depth)

| Lesson | Guardrail layer | One-line version |
|--------|-----------------|------------------|
| 1 | *Intro: what a guardrail is* | A check **around** the AI, not inside it |
| 2 | **L1 · Input** | Block prompt injection, hide personal data, refuse out-of-scope requests |
| 3 | **Output schema** | The PRD must have every required section, or it is rejected |
| 4 | **L2 · Plan** | Max number of specs, every spec must be testable; 👤 human approves the plan |
| 5 | **Memory** | Never store secrets or personal data; only trusted sources go into memory |
| 6 | **L3 · Identity & A2A** | Only registered, authenticated agents; skill must match the task |
| 7 | **L4 · Tool / action** | Sandbox, allow-listed commands, repo-only paths, **tool output is data, not instructions** |
| 8 | **L6 · Runtime limits** | Max 3 review rounds, token/cost budgets, timeouts, circuit breaker |
| 9 | **L5 · Output** + **L7 · Human** | Secret scan, protected files, diff size limit; 👤 human approves the PR |
| 10 | *All layers together* | Red-team the whole system; measure block rate and false-block rate |

### 📊 The eval thread (how do we know it's good?)

| Lesson | What we measure | How |
|--------|-----------------|-----|
| 1 | *Intro: tests vs evals* + a **golden dataset** of 5 requests | Write down what "good" looks like before building |
| 2 | Input guardrail: **% attacks blocked**, **% good requests wrongly blocked** | Small red-team dataset |
| 3 | PRD quality | **LLM-as-judge** with a rubric; compare prompt v1 vs v2 |
| 4 | Plan quality: **traceability** (every requirement → a spec) + router accuracy | Automatic coverage check + labelled specs |
| 5 | Retrieval: **relevance** and **faithfulness** (is the answer really in the source?) | Self-RAG grader scores |
| 6 | **Routing accuracy**: right agent for the spec? | Labelled spec → agent dataset |
| 7 | **Test pass rate** and **steps per task** on small coding tasks | Benchmark tasks with hidden tests |
| 8 | Reviewer **false-approve rate** (the most important metric) | **Seed known bugs** and count how many slip through |
| 9 | **End-to-end**: did the PR meet every acceptance criterion? | Run the golden requests through the whole system |
| 10 | **The flywheel**: production failures → new eval cases → better version | LangSmith experiments + a regression gate |

> **Say it this way:** *"Unit tests grade the homework. Evals grade the student."*

---

## 5 · How the dots connect (earlier modules → where they show up)

| Earlier module | The idea you learned | Where it lives in DevCrew |
|----------------|----------------------|---------------------------|
| [FastAPI for AI](../fastapi-for-ai/) | APIs, Pydantic validation, async, streaming, production setup, guardrails | **Lesson 2** front door; streaming progress in **Lesson 9** |
| [Multi-agent (LangGraph)](../Multi-agent-parallel-execution/) | Nodes, edges, state, supervisor, subgraphs, fan-out/fan-in | The **backbone** of DevCrew; **Lessons 1, 4, 6, 7** |
| [MCP](../mcp/) | Tools through a standard protocol, servers and clients | Developer agents' tools (git, files, tests) in **Lesson 7** |
| [A2A](../a2a/) | Agent Cards, Tasks, Artifacts, discovery by skill | Supervisor finding and calling agents in **Lesson 6** |
| [Reflection](../advanced-agent-patterns/01_reflection/) | Generator ↔ critic loop, stop conditions | PRD critic (**Lesson 3**), test-based reviewer (**Lesson 8**) |
| [Agent Memory](../advanced-agent-patterns/02_agent_memory/) | Short-term vs long-term memory, memory risks | Spec board and "lessons learned" in **Lesson 5** |
| [Self-RAG](../advanced-agent-patterns/03_self_rag/) | Retrieve only when needed, grade what you retrieve | Looking up coding standards in **Lesson 5** |
| [LangSmith tracing](../langsmith/) | Latency, tokens, errors, agent loops in a trace | Switched on in **Lesson 1**, used every lesson, deep dive in **Lesson 10** |
| [Evals & Prompt Hub](../langsmith-evals-prompthub/) | Datasets, LLM-as-judge, prompt versions | Every lesson's eval; prompt versioning from **Lesson 3** |
| [A2A observability](../a2a/observability_lab/) | One trace ID across processes | Following one request through all agents in **Lesson 10** |

---

## 6 · How each lesson is laid out

Every lesson file has the same sections, so students always know what's coming:

1. **Where we are**: today's box on the map
2. **Connecting the dots**: which earlier module(s) we use today
3. **The idea in plain words**: one sentence and an everyday analogy
4. **What we build today**: a diagram and short code sketches
5. **🛡️ Guardrail of the day**
6. **📊 Eval of the day**
7. **Class plan**: a suggested 60-minute timeline
8. **Talking points**: what to say, in 60 seconds
9. **Quiz**: 3–5 questions with hidden answers
10. **Homework / stretch goal**

---

## 7 · The running example (used in every lesson)

So that nothing feels abstract, **one request** flows through all 10 lessons:

> *"Add a **password-reset** feature to our user API. Users enter their email, get a reset link
> that expires in 30 minutes, and can set a new password."*

| Lesson | What happens to this request |
|--------|------------------------------|
| 2 | Accepted by the front door (a "reset everyone's password and email me the list" request is **blocked**) |
| 3 | Becomes a PRD with goals, user stories and acceptance criteria |
| 4 | Split into 3 specs: **A** `/reset-request` endpoint · **B** email template · **C** token table + expiry |
| 5 | Agents look up "our password hashing standard" and last month's lesson "*always rate-limit auth endpoints*" |
| 6 | Supervisor sends A → backend agent, B → frontend agent, C → data agent |
| 7 | The three agents write code at the same time using MCP tools |
| 8 | Reviewer finds `test_expired_token` failing and sends spec C back once; round 2 passes |
| 9 | Branches are merged, scanned, and a PR is opened; a human approves |
| 10 | We open the single trace for the whole run and add the round-2 failure to our eval set |

---

## 8 · What students should be able to say at the end

1. "Real AI systems use **many patterns together**: plan, route, delegate, use tools, reflect, remember."
2. "Guardrails sit at **every boundary**: input, plan, identity, tools, output, budget and human."
3. "**Tests grade the code, evals grade the agents.** We need both."
4. "If it's not **traced**, we can't debug it. If it's not **measured**, we can't improve it."
5. "Autonomous doesn't mean unsupervised. Humans approve **plans and outcomes**."
