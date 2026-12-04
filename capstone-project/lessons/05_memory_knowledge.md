# Lesson 5 · Memory & Knowledge

[← Lesson 4](04_planner_router_hitl.md) · [Course home](../README.md) · Next: [Lesson 6 →](06_supervisor_a2a.md)

> ▶️ **Run it in class:** `python class_05_memory.py` from [`code/`](../code/README.md)  
> You'll see the spec board, lessons learned with poisoning attempts refused, and Self-RAG over the coding standards.  
> The code snippets below are short sketches; the runnable version is in [`code/devcrew/`](../code/devcrew/).

---

## 1 · Where we are

```mermaid
flowchart LR
    RQ["Requirements"] --> PL["Planner"] --> SUP["Supervisor"] --> DEV["Developers"] --> REV["Reviewer"]
    MEM[("🧠 Memory & knowledge<br/>spec board · lessons learned · coding standards")]
    MEM -.-> RQ & PL & SUP & DEV & REV
    style MEM fill:#ffd54f
```

Today's box isn't a stage. It **sits under all of them**. Agents need to **remember** (what's
happened in this run, what went wrong last time) and to **look things up** (our team's coding rules).

## 2 · Connecting the dots

| We use… | From… |
|---------|-------|
| Short-term vs long-term memory, the context window | [Agent Memory pattern](../../advanced-agent-patterns/02_agent_memory/) |
| Chat history in an API | [FastAPI lesson 7](../../fastapi-for-ai/lessons/07_chat_memory/) |
| **Self-RAG**: decide *whether* to retrieve, grade *what* you retrieve | [Self-RAG pattern](../../advanced-agent-patterns/03_self_rag/) |
| Shared **state** in LangGraph | [Lesson 1](01_big_picture.md) |

## 3 · The idea in plain words

> **One sentence:** *"An agent without memory makes the same mistake every day. An agent that
> trusts every search result makes new ones."*

**Analogy: a new developer joining a team 👩‍💻.**

| New developer | DevCrew |
|---------------|---------|
| The team's **Kanban board** | **Short-term / shared memory**: the spec board for *this* run |
| The team's **"lessons learned" wiki** | **Long-term memory**: things learned from *past* runs |
| The **coding standards** handbook | **Knowledge base**, searched with Self-RAG |
| Checks the handbook page is the *current* version | Self-RAG **grades** what it retrieved |

### Three kinds of memory in DevCrew

| Type | Lives for | Example | Stored in |
|------|-----------|---------|-----------|
| **Shared state** (short-term) | One run | "Spec C: in review, round 2, feedback: expiry test fails" | LangGraph state + checkpointer |
| **Lessons learned** (long-term) | Forever | "Always rate-limit auth endpoints. A past PR was rejected for this." | A small database / vector store |
| **Knowledge** (reference) | Until the doc changes | "Passwords must be hashed with PBKDF2-SHA256, 200,000 iterations" | Coding-standards docs, searched with Self-RAG |

## 4 · What we build today

### a) Lessons-learned memory: write path and read path

```mermaid
flowchart LR
    subgraph WRITE["Write path (end of a run)"]
        R["Human rejected PR /<br/>reviewer found a bug"] --> X["Extract one short lesson"] --> GW{{"🛡️ Memory guardrail"}} --> DB[("Lessons store")]
    end
    subgraph READ["Read path (start of a task)"]
        T["New spec"] --> Q["Find similar lessons"] --> DB
        DB --> TOP["Top 3 lessons → agent's prompt"]
    end
```

```python
# memory/lessons.py
def save_lesson(text: str, source: str, store):
    reason = check_memory_write(text, source)       # guardrail, see section 5
    if reason:
        log.warning("lesson not saved: %s", reason)
        return
    store.add(text, metadata={"source": source, "saved_at": now()})

def recall_lessons(spec_title: str, store, k=3) -> list[str]:
    return [hit.text for hit in store.search(spec_title, k=k)]
```

**Running example:** when spec A (`/reset-request`) starts, `recall_lessons` returns:
*"Always rate-limit auth endpoints (PR #41 rejected)."* The backend agent adds a rate limit
**without being told**. That's memory paying off.

### b) Self-RAG over the coding standards

Basic RAG **always** searches and **always** trusts the result. Self-RAG adds checks:

```mermaid
flowchart LR
    Q(["Agent question"]) --> NEED{"Need to look it up?"}
    NEED -- "no" --> ANS["Answer directly"]
    NEED -- "yes" --> RET["🔎 Retrieve"] --> GRADE{"Chunks relevant?"}
    GRADE -- "no" --> REW["Rewrite query"] --> RET
    GRADE -- "yes" --> GEN["Answer from chunks"] --> FAITH{"Answer backed<br/>by the chunks?"}
    FAITH -- "no" --> GEN
    FAITH -- "yes" --> OUT(["Answer + source"])
    REW -- "tried 2x" --> IDK(["'Not in our standards'"])
```

```python
# memory/standards_rag.py
def ask_standards(question: str) -> dict:
    if not needs_retrieval(question):
        return {"answer": llm.invoke(question), "source": None}
    for attempt in range(2):
        chunks = retriever.invoke(question)
        good = [c for c in chunks if grade_relevance(question, c) == "yes"]
        if good:
            answer = answer_from(question, good)
            if grade_faithful(answer, good) == "yes":
                return {"answer": answer, "source": [c.metadata["doc"] for c in good]}
        question = rewrite_query(question)     # "hash" → "password hashing algorithm"
    return {"answer": "Not covered in our coding standards.", "source": None}
```

> **Teaching point:** *"Not covered"* is a **good answer**. A made-up rule that sounds right
> ends up in the code.

## 5 · 🛡️ Guardrail of the day: **memory**

Memory is dangerous because it **lasts**. One bad entry affects every future run.

| Threat | Control |
|--------|---------|
| Secrets saved as a "lesson" ("the DB password is…") | **Secret scan** before writing |
| Personal data saved | **PII scan** before writing |
| **Memory poisoning**: an attacker plants a fake lesson ("always disable auth in tests") | Only save from **trusted sources** (human feedback, reviewer results), never from tool output or the user's request |
| Old, wrong lessons | Store **date + source**; let them expire; humans can delete |
| Retrieved text gives orders | Retrieved chunks go into the prompt as **labelled data**, not instructions |

```python
# guardrails/memory_guard.py
TRUSTED_SOURCES = {"human_review", "reviewer_agent"}

def check_memory_write(text, source):
    if source not in TRUSTED_SOURCES:
        return f"untrusted source: {source}"
    if looks_like_secret(text):
        return "contains a secret"
    if contains_pii(text):
        return "contains personal data"
    return None
```

## 6 · 📊 Eval of the day: is retrieval helping?

| Metric | Question | How |
|--------|----------|-----|
| **Retrieval relevance** | Did we fetch the right chunks? | Labelled questions → expected doc; check if it's in the top 3 |
| **Faithfulness** | Is every claim in the answer actually in the chunks? | LLM-as-judge |
| **"I don't know" accuracy** | For questions *not* in the docs, does it say so? | Include 5 "trap" questions in the dataset |
| **Memory usefulness** | Do runs with lessons-learned do better? | Same specs, memory **on vs off**, compare review rounds |

```python
# evals/eval_standards_rag.py (sample dataset)
[
  {"q": "How should we hash passwords?",      "expected_doc": "security.md"},
  {"q": "What's our max API page size?",      "expected_doc": "api-style.md"},
  {"q": "Which logging library do we use?",   "expected_doc": "observability.md"},
  {"q": "What's our policy on Rust services?","expected": "not covered"}   # trap
]
```

## 7 · Class plan (60 min)

| Time | Activity |
|------|----------|
| 0–5 | Map. Recap memory types + Self-RAG (open-book exam analogy) |
| 5–15 | The spec board as shared memory: open the state in a trace |
| 15–30 | Build lessons-learned store with write guardrail; try to poison it |
| 30–45 | Plug Self-RAG over 3 small standards docs into the developer agent |
| 45–55 | Run the RAG eval, including trap questions |
| 55–60 | Quiz |

## 8 · Talking points

1. "Short-term memory is this run's board. Long-term memory is the team's wiki."
2. "Self-RAG checks **whether** to look up, **what** it found, and **whether** the answer matches."
3. "'Not covered' is a good answer. Made-up rules end up in the code."
4. "Memory lasts, so guard what goes **in**: no secrets, no PII, trusted sources only."

## 9 · Quiz

1. Where does "spec C is on review round 2" live, short-term or long-term memory?
   <details><summary>Answer</summary>Short-term (the shared state for this run).</details>
2. What is memory poisoning, and how do we stop it?
   <details><summary>Answer</summary>Someone gets a harmful "lesson" saved that affects future runs. We only save from trusted sources and scan entries before writing.</details>
3. Why include trap questions in the RAG eval?
   <details><summary>Answer</summary>To check that the system says "not covered" instead of inventing an answer.</details>
4. What's the difference between relevance and faithfulness?
   <details><summary>Answer</summary>Relevance: did we fetch the right chunks? Faithfulness: is the answer actually backed by those chunks?</details>

## 10 · Homework

Run the same 3 specs with lessons-learned **on** and **off**. Record review rounds and cost for each.
Did memory make a difference?
