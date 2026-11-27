# Advanced Agent Pattern 1 · Reflection (Generator ↔ Critic)

> **Theory only.** There's no code in this lesson. It covers the idea, the vocabulary,
> the diagrams and the trade-offs, so you can explain the pattern before you build it.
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

