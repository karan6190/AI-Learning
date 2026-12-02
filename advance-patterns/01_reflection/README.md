# Advanced Agent Pattern 1 · Reflection (Generator ↔ Critic)

> **Theory + live demo.** Sections 1-12 cover the idea, the vocabulary, the diagrams and the
> trade-offs. [Part B](#part-b--live-demo-an-essay-writer-that-critiques-and-rewrites-itself)
> builds it: an **essay writer that critiques and rewrites its own drafts**. The demos run
> **with no API key** (on a built-in mock) and switch to a real LLM on Groq when you add a key.
> The Mermaid diagrams render in VS Code's Markdown preview (`Ctrl+Shift+V`) and on GitHub.

---

## 1 · The one-line idea

**An agent drafts an answer, criticises its own draft, then rewrites it, and repeats
until the draft is good enough.**

A plain LLM call gives you its *first draft*. Reflection gives you a *reviewed and
revised* draft.

---

## 2 · The analogy: a writer and an editor ✍️

| Real world | Reflection pattern |
|------------|--------------------|
| The writer produces a first draft | **Generator** produces an output |
| The editor marks it up in red pen | **Critic** (reflector) produces feedback |
| The writer revises using the notes | **Generator** revises using the critique |
| The editor says "ready to publish" | **Stop condition** is met |

Nobody expects a great article from one draft. The same goes for LLMs: on hard tasks the
first answer is often *almost* right. The model can usually *spot* its mistakes when you
ask it to look, even if it didn't avoid them the first time.

> **Key insight to say out loud:** *checking an answer is often easier than producing
> one.* Reflection uses that gap.

---

## 3 · How the loop works

```mermaid
flowchart LR
    U([User task]) --> G[Generator<br/>write / revise draft]
    G --> C[Critic<br/>review draft against criteria]
    C --> D{Good enough?<br/>or max loops hit?}
    D -- No: feedback --> G
    D -- Yes --> O([Final answer])
```

Step by step:

1. **Generate.** The generator gets the task and writes draft v1.
2. **Reflect.** The critic gets the task and the draft, and returns *specific, actionable*
   feedback, for example "Point 3 has no source" or "The SQL ignores NULLs".
3. **Decide.** Is the draft acceptable? Have we hit the loop limit?
4. **Revise.** If not, the generator gets the task, the previous draft *and* the
   critique, and writes v2.
5. Repeat until the stop condition is met.

Conceptual pseudocode (to read, not to run):

```text
draft = generate(task)
for i in 1..MAX_ROUNDS:
    feedback = critique(task, draft)
    if feedback.is_acceptable:
        break
    draft = revise(task, draft, feedback)
return draft
```

---

## 4 · The three building blocks

### a) Generator
The worker that does the task: writes the code, essay, plan or SQL query. On revision
rounds its prompt includes the earlier draft and the feedback.

### b) Critic (the "reflector")
The reviewer. A good critic is:
- **Criteria-driven.** It checks against an explicit rubric (correctness, completeness,
  tone, format, safety), not "is this good?"
- **Specific.** It points at the exact problem and suggests a fix.
- **Structured.** It returns something a program can read, for example
  `{ "acceptable": false, "issues": [...], "score": 6 }`, so the loop can decide what to do next.

### c) Stop condition
Without one, the loop never ends. Common choices, often used together:
- The critic says **"acceptable"**, or its score passes a **threshold**.
- **Max iterations** (usually 2 or 3). Most of the gain comes in the first one or two rounds.
- **No change.** The new draft is essentially the same as the last one.
- **Budget limit** on tokens, cost or time.

---

## 5 · Variants (from simplest to most powerful)

```mermaid
flowchart TB
    A[1. Self-reflection<br/>same model, same prompt style<br/>“review your answer”] --> B[2. Separate critic<br/>different prompt / persona / model]
    B --> C[3. Grounded critic<br/>uses tools: run tests, execute code,<br/>check sources]
    C --> D[4. Reflexion-style memory<br/>store lessons learned<br/>across attempts]
```

| Variant | How it works | Strength | Weakness |
|---------|--------------|----------|----------|
| **Self-reflection** | The same LLM is asked to "review and improve your answer" | Cheapest, simplest | Shares the same blind spots, so it may approve its own mistakes |
| **Separate critic** | A different system prompt or persona, sometimes a different model | More independent judgement | More cost, more prompts to maintain |
| **Grounded (tool-assisted) critic** | The critic uses *external evidence*: runs unit tests, executes the SQL, checks a search result | **The most reliable.** Feedback rests on facts, not opinion | Only works where you have a way to check |
| **Reflexion (with memory)** | After a failed attempt the agent writes a short "lesson learned" and keeps it for the next attempt or task | Learns across attempts | Memory can fill up with wrong or stale lessons |

> **Teaching point:** a critic is only as good as the **signal** it has. "The test
> failed on line 12" beats "this looks wrong" every time. Ground the critic in real
> evidence whenever you can.

---

## 6 · Where it fits among other patterns

| Pattern | Core question it answers |
|---------|--------------------------|
| **ReAct** (reason + act with tools) | *"What should I do next?"* |
| **Supervisor / routing** | *"Who should do this?"* |
| **Parallel fan-out / fan-in** | *"What can run at the same time?"* |
| **Reflection** | *"Is this output good enough, and how do I make it better?"* |

Reflection **combines** with the others. For example, a supervisor can send work to a
writer agent, and that writer can run its own generator-critic loop inside a subgraph
before handing back.

**Link to LLM-as-judge evals** ([langsmith-evals-prompthub](../../langsmith-evals-prompthub/)):
the *critic* is the same idea as an LLM judge, but used **at runtime, inside the agent**,
to improve *this* answer. Offline evals score answers *after the fact* to improve the
*system*. They use the same idea at a different time and for a different purpose.

---

## 7 · When to use it, and when not to

✅ **Good fit**
- **Code generation.** Run the tests, feed the failures back, fix.
- **Long-form writing.** Reports, summaries and emails that must follow a style guide.
- **Structured output.** Check JSON, SQL or config against a schema or validator.
- **High-stakes answers** where a second look is worth the extra latency.
- Tasks with **clear quality criteria** you can write down.

❌ **Poor fit**
- **Simple lookups or chit-chat.** It adds cost and latency for no gain.
- **Real-time or low-latency UX.** Each round is one or two more LLM calls.
- **No way to judge quality.** If you can't write the rubric, the critic is guessing.
- **Factual gaps.** If the model doesn't *know* the fact, reflecting won't conjure it.
  Add retrieval or tools instead.

---

## 8 · Failure modes to warn people about ⚠️

1. **Rubber-stamp critic.** The critic always says "looks great!", which is common with
   self-reflection. *Fix:* use a separate critic prompt, ask for at least N issues, ground it in tools.
2. **Nitpick spiral.** The critic always finds *something*, so the loop never converges.
   *Fix:* set a max iteration count, a score threshold, and severity levels that ignore cosmetic notes.
3. **Over-correction / drift.** Each revision fixes one thing and breaks another, or
   wanders from the original task. *Fix:* always pass the **original task** back in, not just the feedback.
4. **Sycophantic revision.** The generator accepts wrong feedback and makes the answer
   worse. *Fix:* let the generator push back, and keep the best-scoring draft, not just the last one.
5. **Cost and latency blow-up.** Three rounds can mean six or more LLM calls. *Fix:* use a cheaper
   model for the critic, cap the rounds, and run reflection only on hard or uncertain cases.
6. **Same-model blind spots.** The same model may miss the same error twice. *Fix:* use a
   different model or external checks.

---

## 9 · Design decisions checklist (for building it later)

- [ ] What are the **explicit criteria** the critic checks?
- [ ] Is the critic the **same model or a different one**? Same prompt or a separate persona?
- [ ] Can the critic use **tools** (tests, validators, search) for grounded feedback?
- [ ] What is the critique's **output format** (structured JSON with an `acceptable` flag)?
- [ ] What **stop conditions** apply (threshold, max rounds, no-change, budget)?
- [ ] Do we return the **last** draft or the **best-scoring** draft?
- [ ] Do we **trace every round** (e.g. in LangSmith) so we can see whether reflection helps?
- [ ] Do we have **evals** showing reflection beats a single pass on *our* data?

In LangGraph terms (for the build session), the pattern is two nodes and a
conditional edge: `generate → reflect → (should_continue?) → generate | END`, with the
draft, the feedback history and an iteration counter kept in the graph **state**.

```mermaid
stateDiagram-v2
    [*] --> generate
    generate --> reflect
    reflect --> generate: needs work and rounds < max
    reflect --> [*]: acceptable or rounds == max
```

---

## 10 · Worked example (talk-through)

**Task:** "Write a SQL query for total sales per region for 2025."

| Round | Generator output | Critic feedback |
|-------|------------------|-----------------|
| v1 | `SELECT region, SUM(amount) FROM sales GROUP BY region` | ❌ No date filter for 2025. ❌ Rows with a NULL region get lumped together with no label. |
| v2 | Adds `WHERE order_date >= '2025-01-01' AND order_date < '2026-01-01'` and `COALESCE(region,'Unknown')` | ✅ Filter correct. ⚠️ Add `ORDER BY` for readability (minor). |
| Stop | Critic says acceptable, only minor notes remain, so we **stop** | |

In the *grounded* version, the critic would also **run** the query against a test
database and check the row count, which is more reliable than reading the SQL.

---

## 11 · Talking points (60-second version)

1. "LLMs give you a first draft. Reflection adds a review-and-revise loop, like a writer and an editor."
2. "There are three parts: a **generator**, a **critic** with clear criteria, and a **stop condition**."
3. "The critic is only as good as its evidence. Tests and validators beat opinions."
4. "It costs more calls and more time, so use it where quality matters more than speed."
5. "Always cap the loop, and measure with evals whether it actually helps."

---

## 12 · Check your understanding (quiz)

1. Why can a model improve its own answer if it got it wrong the first time?
   <details><summary>Answer</summary>Checking is often easier than producing. And on a second pass the model has a concrete draft to examine, plus specific feedback.</details>
2. Name two stop conditions.
   <details><summary>Answer</summary>Any two of: critic marks it acceptable or the score passes a threshold, max iterations, no change between drafts, budget limit.</details>
3. What makes a "grounded" critic better than self-reflection?
   <details><summary>Answer</summary>It uses external evidence (tests, execution, sources) instead of the same model's opinion, so it doesn't share the generator's blind spots.</details>
4. When should you *not* use reflection?
   <details><summary>Answer</summary>Simple or low-stakes tasks, latency-sensitive UX, when you can't define quality criteria, or when the issue is missing knowledge (use retrieval instead).</details>
5. How is a runtime critic different from an offline LLM-as-judge eval?
   <details><summary>Answer</summary>The critic improves the current answer during the run. Offline evals score many answers afterwards to improve the system (prompts, models).</details>

---

# Part B · Live demo: an essay writer that critiques and rewrites itself

The task: *"Write a persuasive essay of about 300 words, in 4-5 paragraphs, on: Should companies
adopt a four-day work week? Take a clear position."* We solve it three ways and compare.

## Setup (once)

```bash
cd advanced-agent-patterns/01_reflection
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt    # or: uv pip install -r requirements.txt
```

That's enough to run every demo on the **mock LLM** (free, offline, the same output every time).
To use a real model, copy `.env.example` to `.env` and add a free Groq key from
<https://console.groq.com/keys>. Set `MOCK_LLM=true` to force the mock even with a key.

> The mock only knows the four-day-week essay. With a real LLM you can pass any topic:
> `python 03_reflection_agent.py "Should cities ban cars from their centres?"`

## The four demos at a glance

| Script | What it shows | LLM calls (mock) | Final score (mock) |
|--------|---------------|------------------|--------------------|
| [01_single_draft.py](01_single_draft.py) | Baseline: one call, first draft shipped as-is | 1 | 1.6 / 5 ❌ |
| [02_self_critique.py](02_self_critique.py) | Naive self-reflection: *"review your essay and improve it"*. Same model, no rubric | 3 | 2.0 / 5 ❌ |
| [03_reflection_agent.py](03_reflection_agent.py) | LangGraph **generator ↔ critic** loop with a rubric, hard checks and stop rules | 6 | 4.4 / 5 ✅ |
| [04_compare.py](04_compare.py) | All three side by side: rubric scores and cost | n/a | n/a |

```mermaid
flowchart LR
    T([Task]) --> G[generate<br/>v1: write_draft<br/>v2+: revise]
    G --> R[reflect<br/>LLM rubric critic<br/>+ hard checks]
    R -->|needs work and<br/>rounds left| G
    R -->|acceptable / max rounds /<br/>no change| F[finalize<br/>return BEST draft]
    F --> E([Essay])
```

## Demo script (about 10 minutes): what to run and what to say

1. **`python 01_single_draft.py`.** *"This is a normal LLM call. It's fluent and on topic, but it
   has no position, no evidence, no counter-argument and a non-ending. The critic can see all of
   that. The model has the knowledge to fix it, but a single call never uses it."*
2. **`python 02_self_critique.py`.** *"The cheapest kind of reflection: ask it to review its own
   work. It calls the essay 'clear, balanced and well organised', removes a few filler words and
   stops. Style went up and nothing else changed. That's the **rubber-stamp critic**."*
3. **`python 03_reflection_agent.py`.** Walk through the rounds:
   - **v1 → critic:** 7 specific notes, each with a criterion, a severity, the problem and a fix.
     Point out the `(check)` items: word count, paragraph count and filler phrases are measured
     by **code**, so they're facts, not opinions.
   - **v2:** the reviser fixes the top major issues (thesis, evidence, counter-argument). The score
     goes from 1.6 to 3.6, but the structure is still weak, so we go round again.
   - **v3:** a real conclusion and a third body paragraph. The score passes 4.0 with no major
     issues, so **code** (not the model) decides to stop.
   - *"Each revision gets the **original task** plus the notes, which stops the essay drifting."*
   - Add `--graph` to print the compiled LangGraph as Mermaid.
4. **`python 04_compare.py`.** *"Reflection gives the best essay, at about 6× the calls and
   20× the tokens of a single draft. Use it where quality matters more than latency."*

## How the code maps to the concepts

| Concept (Part A) | Where it lives |
|------------------|----------------|
| Generator | `write_draft()` and `revise()` in [common.py](common.py), the `generate` node in demo 3 |
| Critic with **explicit criteria** | `RUBRIC` and `critique()`: a separate "demanding tutor" persona that scores 1-5 per criterion |
| **Structured** feedback | `critique()` returns `{scores, overall, acceptable, issues[{criterion, severity, problem, fix}]}` |
| **Grounded** critic | `hard_checks()`: word count, paragraph count and banned filler phrases, merged into the issues |
| Stop condition | `reflect()` sets `stop_reason`: acceptable, `MAX_ROUNDS` reached, or the draft didn't change |
| "Acceptable" decided by code | `overall >= PASS_SCORE and no major issues`. We never ask the model "is it good?" |
| Avoid drift | `revise()` always receives the **original task**, not only the notes |
| Avoid sycophantic revision | `revise()` is told it may ignore wrong notes and must not invent statistics |
| Return the **best** draft | `finalize()` picks the highest-scoring round, not just the last |
| Rubber-stamp failure mode | `self_review()`, demo 2 |
| Cost | `STATS` counts LLM calls and approximate tokens in every demo |

## Try it yourself

- **Raise the bar:** set `PASS_SCORE = 4.5` in `common.py` and watch the loop hit `MAX_ROUNDS`.
  Then look at which draft `finalize()` returns.
- **Add a rubric criterion,** for example `"audience": "Written for a busy CEO: no jargon"`.
  The critic prompt and the score table pick it up automatically.
- **Add a hard check,** for example "every body paragraph must contain a number". This is the
  writing equivalent of running the unit tests.
- **Use a different model for the critic** (for example a larger Groq model) to reduce
  same-model blind spots.
- With a real LLM, look for **invented statistics** in the revisions. Reflection improves
  structure and argument; it can't supply facts the model doesn't have (section 7).

---
