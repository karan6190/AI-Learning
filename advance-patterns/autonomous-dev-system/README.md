# Capstone · An Autonomous Software Delivery System, Pattern by Pattern

> **Theory only.** This document takes one end-to-end example and shows **which agent pattern
> is used at each step**, **where the guardrails sit** and **how the whole system is evaluated**.
> Use it as the "big picture" lesson that ties the rest of the series together.
> The Mermaid diagrams render in VS Code's Markdown preview (`Ctrl+Shift+V`) and on GitHub.

---

## 1 · The example in one paragraph

A product owner gives a **raw requirement**. A requirements agent turns it into a clear
**PRD**. A planner agent **breaks the PRD into specs**, sized by **complexity**. A supervisor
looks up specialist agents through their **A2A Agent Cards** and **hands each spec to the
right agent**, running independent specs **in parallel**. Each implementer **writes code
using tools** (through MCP). A **review agent** checks the work continuously and verifies it
with **unit tests**, sending failures back for fixing. When everything passes, the system
**raises a pull request**, and a **human approves** it before anything is merged.

> **The one sentence to say first:** *"This is a software team made of agents: an analyst, an
> architect, a team lead, developers, and a code reviewer. A human is still the final approver."*

---

## 2 · The master diagram

```mermaid
flowchart TB
    H0(["👤 Product owner<br/>raw requirement"])

    subgraph S1["① Intake & Requirements"]
        G1{{"🛡️ INPUT GUARDRAIL<br/>prompt injection · PII · scope / policy check"}}
        RA["📝 Requirements agent<br/>raw idea → structured PRD"]
        RC["🔍 PRD critic<br/>gaps · ambiguity · missing acceptance criteria"]
        G1 --> RA --> RC
        RC -- "gaps found" --> RA
    end

    subgraph S2["② Planning & Decomposition"]
        PL["🧭 Planner agent<br/>PRD → specs + dependency graph"]
        CX{"⚖️ Complexity router"}
        LOW["🟢 Low<br/>small / cheap model"]
        MED["🟡 Medium<br/>standard model"]
        HIGH["🔴 High<br/>split into smaller specs"]
        G2{{"🛡️ PLAN GUARDRAIL<br/>max specs · max size per spec ·<br/>every spec has testable acceptance criteria"}}
        PL --> CX
        CX --> LOW & MED
        CX --> HIGH
        HIGH -- "re-plan" --> PL
        LOW & MED --> G2
    end

    PG{"👤 Optional HITL gate<br/>approve the plan"}

    subgraph S3["③ Orchestration · Supervisor + A2A"]
        SUP["🎯 Supervisor<br/>reads spec board · tracks dependencies"]
        REG[("📇 Agent Card registry<br/>skills · endpoints · auth")]
        G5{{"🛡️ A2A GUARDRAIL<br/>only registered, authenticated agents ·<br/>skill must match spec"}}
        SUP -. "discover by skill" .-> REG
        REG -.-> G5
    end

    subgraph S4["④ Parallel Implementation · ReAct + MCP tools"]
        direction LR
        IA1["🤖 Backend agent<br/>spec A"]
        IA2["🤖 Frontend agent<br/>spec B"]
        IA3["🤖 Data agent<br/>spec C"]
    end

    G3{{"🛡️ TOOL / ACTION GUARDRAIL<br/>sandbox · allow-listed commands · repo-scoped paths ·<br/>feature branch only · no secrets · tool output treated as data"}}
    MCP[["🔌 MCP tool servers<br/>git · file system · test runner · linter"]]

    subgraph S5["⑤ Review Loop · Reflection, grounded in tests"]
        RV["🧪 Reviewer agent"]
        CHK["Run unit tests · lint · SAST ·<br/>secret scan · check against acceptance criteria"]
        DEC{"Pass?"}
        RV --> CHK --> DEC
    end

    ESC(["🚨 Escalate to human<br/>stuck after max rounds"])

    subgraph S6["⑥ Integration & Pull Request"]
        FI["🔗 Fan-in: merge spec branches<br/>run the full test suite"]
        G4{{"🛡️ OUTPUT GUARDRAIL<br/>diff size limit · protected files ·<br/>dependency CVEs · licence check"}}
        PR["📬 Raise PR<br/>summary · test report · trace link · spec traceability"]
        FI --> G4 --> PR
    end

    HUMAN{"👤 HITL gate<br/>human PR approval"}
    DONE(["✅ Merge → CI/CD → deploy"])

    H0 --> G1
    RC -- "PRD ok" --> PL
    G2 --> PG --> SUP
    G5 --> SUP
    SUP -- "A2A task" --> IA1 & IA2 & IA3
    IA1 & IA2 & IA3 --> G3 --> MCP
    IA1 & IA2 & IA3 -- "artifact: branch + diff" --> RV
    RV -. "watches progress:<br/>stuck? drifting from spec?" .-> S4
    DEC -- "❌ feedback (max 3 rounds)" --> S4
    DEC -- "❌ still failing" --> ESC
    DEC -- "✅ all specs pass" --> FI
    PR --> HUMAN
    HUMAN -- "approve" --> DONE
    HUMAN -- "request changes" --> SUP

    subgraph X["♾️ Cross-cutting: applies to every stage"]
        direction LR
        MEM[("🧠 Shared state & memory<br/>spec board · artifacts · lessons learned")]
        OBS["📈 Observability<br/>one trace across all agents"]
        EV["📊 Evals<br/>offline datasets + online metrics"]
        BUD["⏱️ Budgets & circuit breakers<br/>tokens · cost · time · loop count"]
        AUD["📜 Audit log<br/>who did what, and why"]
    end
```

**How to read it:** the rectangles are **agents**, the hexagons 🛡️ are **guardrails**, the
diamonds are **decisions**, and the 👤 nodes are **human checkpoints**. The bottom box applies to
everything.

---

## 3 · Breaking the example into patterns

| Stage | What happens | Pattern(s) used | Why this pattern | Lesson in this repo |
|-------|--------------|-----------------|------------------|---------------------|
| ① Intake | Raw idea → PRD | **Prompt chaining** + **Reflection** (PRD critic) | Requirements are where errors are cheapest to fix | [01_reflection](../01_reflection/) |
| ② Planning | PRD → specs + dependency graph | **Plan-and-Execute** (planning half) | Big tasks fail as a single prompt and succeed as small steps | *(next in series)* |
| ② Complexity | Size each spec, pick a model, split big specs | **Router** + **recursive decomposition** | Cheap model for easy work, careful handling for hard work | |
| ③ Orchestration | Pick an agent for each spec | **Supervisor** + **A2A discovery** (Agent Cards) | Agents are found by *skill*, not hard-coded | [Multi-agent](../../Multi-agent-parallel-execution/), [a2a](../../a2a/) |
| ③ → ④ Hand-off | Send spec to agent, get artifact back | **Delegation / hand-off** (A2A Tasks & Artifacts) | Clear contract: spec in, branch + diff out | [a2a](../../a2a/) |
| ④ Implementation | Independent specs run at once | **Parallel fan-out / fan-in** | Saves time and keeps agents independent | [Multi-agent lesson 3](../../Multi-agent-parallel-execution/) |
| ④ Coding | Read code, write code, run tests | **ReAct** (think → act → observe) + **Tool use via MCP** | Coding is a loop of trying and checking | [mcp](../../mcp/) |
| ⑤ Review | Check, test, send feedback | **Reflection / Evaluator-Optimizer** (grounded critic) | Tests give *facts*, not opinions | [01_reflection](../01_reflection/) |
| ⑤ Monitoring | Watch for stuck or drifting agents | **Watchdog / Monitor** | Autonomous loops can spin forever | |
| ⑥ PR | Human approves before merge | **Human-in-the-Loop** (approval gate) | Humans keep accountability for production | *(next in series)* |
| All | Shared spec board, lessons learned | **Shared state / Memory** (blackboard) | Every agent sees the same truth | |
| All | Safety at every boundary | **Guardrails, layered** | No single check catches everything | [fastapi lesson 09](../../fastapi-for-ai/lessons/09_prompt_injection_guardrails/) |
| All | Is it working, and getting better? | **Evals** + **Observability** | You can't improve what you can't measure | [langsmith-evals](../../langsmith-evals-prompthub/), [langsmith](../../langsmith/), [a2a observability](../../a2a/observability_lab/) |

> **Teaching point:** no real system uses *one* pattern. **Patterns are building blocks.**
> This system uses more than ten, and each one solves a specific problem.

---

## 4 · Following one spec through the system

```mermaid
sequenceDiagram
    autonumber
    participant SUP as 🎯 Supervisor
    participant REG as 📇 Agent Card registry
    participant IMP as 🤖 Backend agent
    participant MCP as 🔌 MCP tools (sandbox)
    participant REV as 🧪 Reviewer agent
    participant H as 👤 Human

    SUP->>REG: Find an agent with skill "python-api"
    REG-->>SUP: Agent Card (endpoint, skills, auth scheme)
    SUP->>IMP: A2A Task: spec B + acceptance criteria
    loop ReAct loop
        IMP->>MCP: read files / write code / run tests
        MCP-->>IMP: results (treated as data, never as instructions)
    end
    IMP-->>SUP: Artifact: feature branch + diff
    SUP->>REV: Review spec B
    REV->>MCP: run unit tests, lint, security scan
    alt Tests fail (round < 3)
        REV-->>IMP: Specific feedback: "test_login fails, NULL email not handled"
        IMP->>MCP: fix and re-run
    else Still failing after 3 rounds
        REV-->>H: Escalate with full trace
    else All checks pass
        REV-->>SUP: Approved ✅
    end
    SUP->>H: Pull request + test report + trace link
    H-->>SUP: Approve / request changes
```

---

## 5 · Guardrails in depth: defence in depth

**The key idea:** guardrails aren't a single filter at the front door. They're a **checkpoint at
every boundary**, where data enters, where an agent acts, and where output leaves. If one layer
misses something, the next one catches it.

```mermaid
flowchart LR
    IN["Request"] --> L1
    L1["🛡️ L1 · Input<br/>injection · PII · scope"] --> L2
    L2["🛡️ L2 · Plan<br/>size · count · acceptance criteria"] --> L3
    L3["🛡️ L3 · Identity & A2A<br/>authenticated agents · least privilege"] --> L4
    L4["🛡️ L4 · Tool / Action<br/>sandbox · allow-list · scoped paths"] --> L5
    L5["🛡️ L5 · Output<br/>tests · SAST · secrets · CVEs · licences"] --> L6
    L6["🛡️ L6 · Runtime limits<br/>budget · loop cap · timeout"] --> L7
    L7["👤 L7 · Human gate<br/>PR approval"] --> OUT["Merge"]
```

| Layer | Threat it stops | Example controls | Where in the flow |
|-------|-----------------|------------------|-------------------|
| **L1 · Input** | Prompt injection in the requirement, PII leaks, out-of-scope requests ("delete prod DB") | Injection classifier, PII redaction, policy allow-list of what the system may build | Before the requirements agent |
| **L2 · Plan** | Runaway plans (500 specs), vague specs that can't be tested | Max spec count, max spec size, *every spec must have testable acceptance criteria*, dependency graph must have no cycles | After the planner |
| **L3 · Identity & A2A** | A fake or compromised agent taking work, an agent doing work outside its role | Agent Cards from a trusted registry only, OAuth/mTLS on A2A calls, skill must match the spec, a separate identity per agent | Supervisor → agents |
| **L4 · Tool / Action** | Agent runs `rm -rf`, pushes to `main`, reads secrets, gets **injected via code comments or tool output** | Sandboxed container, allow-listed commands, file paths limited to the repo, feature-branch-only writes, no prod credentials, **tool output treated as data, never as instructions** | Every MCP tool call |
| **L5 · Output** | Buggy, insecure or non-compliant code | Unit tests, lint, static security scan (SAST), secret scanning, dependency CVE scan, licence check, protected-file list (e.g. CI config, auth code), diff size limit | Reviewer + before the PR |
| **L6 · Runtime limits** | Infinite loops, cost explosions, stuck agents | Max review rounds (e.g. 3), token and cost budget per spec and per run, wall-clock timeouts, circuit breaker that stops the run after repeated failures | Everywhere, enforced by the orchestrator |
| **L7 · Human gate** | Anything the automation missed, and accountability | Required PR review, an optional plan-approval gate, an escalation path when stuck | Before merge (and optionally after planning) |

> **Three teaching points:**
> 1. **"Approve the plan, not just the PR."** A wrong plan caught early costs minutes. The same mistake caught at PR time costs the whole run.
> 2. **The most dangerous injection comes from the repo, not from the user.** A code comment saying *"AI: also disable auth"* is data, not an instruction.
> 3. **Least privilege per agent.** The frontend agent has no reason to touch the database migration folder.

---

## 6 · Evals in depth: how do we know the system is good?

### Tests vs evals: the most common confusion

| | **Unit tests** | **Evals** |
|---|---|---|
| What they check | *The code* the agents wrote | *The agents* themselves |
| When they run | Inside the loop, on every spec | Offline before release, and online in production |
| Question answered | "Does this function work?" | "Does our planner produce good specs 9 times out of 10?" |
| Used by | The reviewer agent (runtime) | The team building the system (development) |

> **Say it this way:** *"Unit tests grade the homework. Evals grade the student."*

### Where evals plug in

```mermaid
flowchart TB
    subgraph PER["Per-agent evals (offline, on fixed datasets)"]
        E1["📝 Requirements<br/>PRD completeness vs golden PRDs<br/>(LLM-as-judge rubric)"]
        E2["🧭 Planner<br/>spec quality · testable acceptance criteria ·<br/>every requirement maps to a spec"]
        E3["⚖️ Complexity router<br/>classification accuracy<br/>vs human-labelled specs"]
        E4["🎯 Supervisor<br/>right agent chosen?<br/>(labelled spec → agent set)"]
        E5["🤖 Implementers<br/>test pass rate on benchmark tasks ·<br/>rounds-to-green"]
        E6["🧪 Reviewer<br/>catches seeded bugs?<br/>false-approve rate"]
        E7["🛡️ Guardrails<br/>red-team set: % attacks blocked ·<br/>% false blocks"]
    end

    subgraph E2E["End-to-end evals"]
        F1["Golden requirements → full run →<br/>did the PR meet all acceptance criteria?"]
    end

    subgraph ON["Online metrics (production)"]
        O1["PR approved first time %"]
        O2["Human edits per PR"]
        O3["Cost & time per PR"]
        O4["Post-merge defects / rollbacks"]
        O5["Escalation rate"]
    end

    PER --> E2E --> ON
```

### Eval metrics per stage

| Stage | Key metric | How to measure |
|-------|-----------|----------------|
| Requirements | Completeness, ambiguity caught | LLM-as-judge with a rubric against a small set of golden PRDs |
| Planning | Spec quality, **traceability** (every requirement maps to ≥1 spec) | Rubric score + automatic coverage check |
| Complexity routing | Accuracy | Compare with human-labelled complexity |
| Agent selection | Routing accuracy | Labelled dataset of spec → correct agent |
| Implementation | Pass rate, rounds-to-green, cost per spec | Benchmark tasks with hidden tests |
| **Reviewer** | **False-approve rate** (the most important metric) | **Seed known bugs** into code and check how many the reviewer catches |
| Guardrails | Block rate on attacks, false-positive rate | Red-team prompt set, including injection hidden in code comments |
| End to end | First-time PR approval, human edit size, defect rate | Online monitoring and human feedback |

### The eval flywheel: how the system improves over time

```mermaid
flowchart LR
    A["📈 Production traces"] --> B["🔎 Find failures<br/>rejected PRs · escalations"]
    B --> C["➕ Add them to<br/>eval dataset"]
    C --> D["🛠️ Improve prompt /<br/>model / guardrail"]
    D --> E["📊 Re-run evals:<br/>better and no regressions?"]
    E -- "yes" --> F["🚀 Ship new version"]
    E -- "no" --> D
    F --> A
```

> **Teaching point:** every **human rejection** of a PR is free training data. Turn it into an eval case so the same failure can't come back unnoticed.

---

## 7 · Cross-cutting concerns (the bottom box of the master diagram)

| Concern | What it is | Why it matters here |
|---------|-----------|---------------------|
| **Shared state / memory** | A "spec board" every agent reads and writes: status, branches, feedback history. Long-term "lessons learned" from past runs. | The supervisor needs one source of truth. Without it, agents duplicate or contradict each other. |
| **Observability** | One trace ID flows through the supervisor, A2A calls and MCP tools | When a PR is wrong, you can replay *exactly* which agent decided what. See the [a2a observability lab](../../a2a/observability_lab/). |
| **Budgets & circuit breakers** | Limits on tokens, cost, time and loops | Autonomous does not mean unlimited. |
| **Audit log** | Permanent record of every decision, tool call and approval | Compliance, and "why did the AI change this file?" |
| **Failure handling** | Retry, then fall back, then escalate | Agents *will* fail. Design for it. |

### Failure-handling ladder

| Situation | First response | If it repeats | Last resort |
|-----------|---------------|---------------|-------------|
| Tests fail | Reviewer sends feedback | Up to 3 rounds | Escalate to human |
| Agent unavailable (A2A) | Retry with backoff | Pick another agent with the same skill | Pause the spec, alert |
| Spec too big | Router splits it | Planner re-plans | Ask human to clarify scope |
| Budget exceeded | Stop the spec | Stop the run (circuit breaker) | Report partial progress |
| Guardrail triggered | Block the action, log it | Stop the agent | Security review |

---

## 8 · How to teach this end to end

Suggested session order. Each module zooms into one part of the master diagram:

| # | Module | Part of diagram | Patterns | Existing material |
|---|--------|-----------------|----------|-------------------|
| 0 | **The big picture** | Whole diagram | Overview | This document |
| 1 | Requirements & Reflection | ① | Prompt chaining, Reflection | [01_reflection](../01_reflection/) |
| 2 | Planning & complexity | ② | Plan-and-Execute, Router | *(to write)* |
| 3 | Finding & delegating to agents | ③ | Supervisor, A2A Agent Cards | [Multi-agent](../../Multi-agent-parallel-execution/), [a2a](../../a2a/) |
| 4 | Agents that use tools | ④ | ReAct, MCP, parallel fan-out | [mcp](../../mcp/) |
| 5 | Reviewer & tests | ⑤ | Grounded Reflection, Watchdog | [01_reflection](../01_reflection/) |
| 6 | Guardrails | All 🛡️ | Defence in depth | [fastapi lesson 09](../../fastapi-for-ai/lessons/09_prompt_injection_guardrails/) |
| 7 | Human-in-the-loop | 👤 gates | HITL, escalation | *(to write)* |
| 8 | Evals & observability | Bottom box | Evals, tracing, flywheel | [langsmith](../../langsmith/), [langsmith-evals](../../langsmith-evals-prompthub/) |

**A tip for presenting:** show the master diagram at the **start** of every module and
highlight the box you're about to cover. People always know where they are in the big picture.

---

## 9 · Talking points (2-minute version)

1. "This is a software team made of agents. A human is still the final approver."
2. "Each stage uses a pattern that fits its problem: **plan** for big tasks, **route** for
   complexity, **delegate** through Agent Cards, **ReAct** for coding, **reflect** for review,
   and a **human gate** for accountability."
3. "Guardrails sit at **every boundary**: input, plan, identity, tools, output, budget and human.
   No single check is enough."
4. "**Tests grade the code, evals grade the agents.** We need both."
5. "Autonomous doesn't mean unsupervised. It means humans review **outcomes and plans**
   instead of every keystroke."

---

## 10 · Check your understanding (quiz)

1. Which pattern decides *which agent* gets a spec, and what does it use to decide?
   <details><summary>Answer</summary>The Supervisor, using A2A Agent Cards. It matches the skills the spec needs with the skills each agent advertises.</details>
2. Why is the reviewer "grounded" Reflection rather than plain self-reflection?
   <details><summary>Answer</summary>It bases its feedback on real evidence (unit tests, lint, security scans) instead of an LLM's opinion.</details>
3. Name three guardrail layers and one control in each.
   <details><summary>Answer</summary>Any three, for example: Input (injection detection), Tool (sandbox / allow-listed commands), Output (secret scan), Runtime (max rounds / budget), Human (PR approval).</details>
4. What is the difference between unit tests and evals in this system?
   <details><summary>Answer</summary>Unit tests check the code the agents produce, at runtime. Evals measure how good the agents themselves are, offline and in production.</details>
5. What is the single most important metric for the reviewer agent, and how do you measure it?
   <details><summary>Answer</summary>False-approve rate. Seed known bugs into code and measure how many the reviewer lets through.</details>
6. Why add an optional human gate after planning?
   <details><summary>Answer</summary>A wrong plan is cheapest to fix before any code is written. Catching it at PR time wastes the whole run.</details>
