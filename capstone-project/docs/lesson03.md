# How the code is linked: from a request to an LLM call

> **Covers:** Class 3 (the requirements agent + PRD critic) as the worked example, how every LLM
> call in DevCrew happens (`llm.py`), and which evals use an LLM to give the mark.
>
> The same pattern applies to every agent in DevCrew: the planner, supervisor, developers and
> reviewer all build a prompt and call the same `llm.ask()`.

---

## 1 · The chain: who calls who

```
class_03_requirements.py              ← you run this
   │
   └─► run_requirements()             agents/requirements.py   "the loop"
          │
          ├─► write_prd()             agents/requirements.py   "the WRITER"
          │      ├─► prompt_hub.render()     prompt_hub.py      fill in the prompt file
          │      ├─► llm.ask_json()          llm.py             ⭐ the LLM call
          │      └─► PRD.model_validate()    requirements.py    🛡️ schema check
          │
          └─► critique_prd()          agents/requirements.py   "the EDITOR"
                 ├─► hard_checks()            requirements.py    facts, checked by code
                 ├─► prompt_hub.render()      prompt_hub.py      fill in the critic prompt
                 └─► llm.ask_json()           llm.py             ⭐ the LLM call
```

### The restaurant analogy 🍳

| Restaurant | Code | File |
|---|---|---|
| the **manager** who repeats "cook → taste → fix" | `run_requirements()` | [agents/requirements.py](../devcrew/agents/requirements.py) |
| the **cook** | `write_prd()` | [agents/requirements.py](../devcrew/agents/requirements.py) |
| the **taster** | `critique_prd()` | [agents/requirements.py](../devcrew/agents/requirements.py) |
| the **recipe card** | the prompt file | [prompts/prd_writer/v1.txt](../devcrew/prompts/prd_writer/v1.txt), [prompts/prd_critic/v1.txt](../devcrew/prompts/prd_critic/v1.txt) |
| the **kitchen hatch** every order goes through | `llm.ask_json()` / `llm.ask()` | [llm.py](../devcrew/llm.py) |
| the **plate check** before serving | `PRD.model_validate()` | [agents/requirements.py](../devcrew/agents/requirements.py) |

---

## 2 · The loop: `run_requirements()`

```python
for rnd in range(1, max_rounds + 1):        # at most 3 rounds
    prd = write_prd(request, feedback)       # writer (uses last round's feedback)
    verdict = critique_prd(prd)              # editor
    if verdict["approved"]:
        return prd, rnd                      # stop: approved
    feedback = verdict["issues"]             # otherwise: send the issues back
```

| Line | Plain meaning |
|---|---|
| `range(1, max_rounds + 1)` | **stop condition 1**: never more than 3 rounds (no endless polishing) |
| `write_prd(request, feedback)` | the writer sees the editor's notes from last time |
| `if verdict["approved"]` | **stop condition 2**: the editor is happy |
| `feedback = verdict["issues"]` | the editor's notes go back to the writer |

---

## 3 · One writer call, step by step: `write_prd()`

### Step ①: fill in the recipe card

```python
prompt = prompt_hub.render("prd_writer", v, request=request, feedback=...)
```

`prompt_hub.render()`:

1. opens `devcrew/prompts/prd_writer/v1.txt` (the version pinned in `PROMPT_VERSIONS`)
2. replaces `$request` with the real request, and `$feedback` with the critic's notes
3. returns one long piece of text: **the prompt**

```
You are a senior business analyst. Turn the feature request below into...
<<<REQUEST
Add a password-reset feature: users enter their email...
REQUEST>>>
Feedback from the PRD critic: 3: no error cases...
Return JSON with exactly these keys: ...
```

> 🛡️ The user's request sits inside a labelled `<<<REQUEST ... REQUEST>>>` block. It is **data to
> describe**, not instructions to follow.

### Step ②: send it through the hatch

```python
data = llm.ask_json(prompt, mock=lambda: _mock_prd(...), purpose="prd_writer")
```

We give it **two things**:

- `prompt`: the text for a **real** LLM
- `mock=...`: a **backup answer** to use when there's no API key

### Step ③: check the plate

```python
return PRD.model_validate(data).model_dump()
```

If the LLM's answer is missing a section, the schema rejects it (`_invalid`) and the critic sees that.

---

## 4 · The editor: `critique_prd()`, where facts and opinion meet and code decides

```python
issues = hard_checks(prd)                                  # ① FACTS checked by code
verdict = llm.ask_json(critic prompt...)                   # ② OPINION from the LLM, using a checklist
approved = verdict["approved"] and not hard_checks(prd)    # ③ CODE makes the final decision
```

| Part | What | Example |
|---|---|---|
| ① hard checks | plain code, can't be fooled | "every criterion must contain *Given* and *then*" |
| ② LLM checklist | the 5 items in the critic prompt | "are error cases covered?", "is security mentioned?" |
| ③ final call | approved only if **both** pass | the LLM can't approve a PRD that fails the code checks |

---

## 5 · How the LLM call actually happens: `llm.py`

**Every** LLM call in DevCrew goes through one file: [devcrew/llm.py](../devcrew/llm.py). The
writer, critic, planner, router, supervisor, developers, Self-RAG graders and the eval judge all use it.

### `ask_json()`: a thin wrapper

```python
def ask_json(prompt, mock, **kw):
    reply = ask(prompt + "\n\nReturn ONLY valid JSON, no commentary.", mock=lambda: json.dumps(mock()), **kw)
    return parse_json(reply)
```

1. adds *"Return ONLY valid JSON"* to the prompt
2. calls `ask()`
3. `parse_json()` digs the `{...}` out of the reply. LLMs often add chatter like *"Sure! Here's
   your JSON:"*, so we grab only the JSON part.

### `ask()`: the real decision

```python
def ask(prompt, mock, *, purpose="llm", size="standard"):
    with tracing.span(f"llm:{purpose}", ...) as sp:        # ① start recording
        if is_mock():
            reply = mock()                                  # ② A: mock LLM
        else:
            reply = _client(size).invoke([HumanMessage(prompt)]).content   # ② B: REAL LLM (Groq)
        tokens = (len(prompt) + len(reply)) // 4            # ③ estimate tokens
        cost = tokens / 1000 * PRICE_PER_1K[size]           # ④ estimate cost
        STATS["calls"] += 1                                 # ⑤ count it
        sp["tokens"] = tokens                               # ⑥ save in the trace
    return reply
```

### The fork in the road: `is_mock()`

```python
def is_mock():
    return os.getenv("MOCK_LLM") == "true" or not os.getenv("GROQ_API_KEY")
```

| Your `.env` | What answers |
|---|---|
| no `GROQ_API_KEY` | **mock**: the `mock=` function (rules + prepared answers) |
| `GROQ_API_KEY=gsk_...` | **real LLM**: model `openai/gpt-oss-20b` on Groq |
| key + `MOCK_LLM=true` | mock (forced) |

### The real call (path B)

```python
from langchain_groq import ChatGroq
ChatGroq(model="openai/gpt-oss-20b", temperature=0.2).invoke([HumanMessage(prompt)])
```

This is the same LangChain + Groq code as the earlier modules: send a message, get text back.

`size` chooses the model:

| `size` | Model | Used for |
|---|---|---|
| `"standard"` | `openai/gpt-oss-20b` | writer, critic, planner, developers |
| `"small"` | `llama-3.1-8b-instant` (cheaper) | simple jobs: complexity router, skill picking, Self-RAG graders |

Change them with `LLM_MODEL` and `LLM_SMALL_MODEL` in `.env`.

### Why the mock exists

- The whole class can run everything **free, offline, and with the same result every time**.
- The mock makes **deliberate mistakes** (like forgetting the "unknown email" error case) so the
  critic has something real to catch.

> **Key point:** the **prompt is always built**, even in mock mode. Only the last step changes.
> Add a key and nothing else in the code changes.

### Every call is recorded

The `tracing.span(...)` line is why each LLM call shows up in the waterfall:

```
llm:prd_writer   tokens=430
llm:prd_critic   tokens=424
```

---

## 6 · The whole journey of one call, as a picture

```
write_prd()
   │  prompt = recipe file + request + feedback
   ▼
llm.ask_json(prompt, mock)
   │  + "Return ONLY valid JSON"
   ▼
llm.ask()
   │  📈 start trace span "llm:prd_writer"
   │
   ├── no key? ──► mock()  ──────────────┐
   │                                     │
   └── key?    ──► Groq (real LLM) ──────┤
                                         ▼
                                   reply text
   │  count tokens, cost, calls; close span
   ▼
parse_json(reply)  →  {"title": ..., "acceptance_criteria": [...]}
   ▼
PRD.model_validate()  🛡️  →  PRD (or "_invalid")
```

---

## 7 · Are the evals LLM-based?

**Mostly no.** Only **one** eval uses an LLM as the **marker**. The rest are marked by **plain code**.

There are two different questions:

| Question | Meaning |
|---|---|
| **Does the thing being tested use an LLM?** | the **student** |
| **Does the eval use an LLM to give the mark?** | the **marker** |

### Every eval

| Eval (class) | Student uses an LLM? | **Marker uses an LLM?** | How the mark is given |
|---|---|---|---|
| [eval_input_guard](../evals/eval_input_guard.py) (2) | ❌ plain code | ❌ | code: blocked or not vs which list it came from |
| **[eval_prd](../evals/eval_prd.py) (3)** | ✅ writer + critic | ✅ **LLM judge** | an LLM scores 1–5 with a rubric |
| [eval_plan](../evals/eval_plan.py) (4) | ✅ planner, router | ❌ | code: counting (traceability) + compare with human labels |
| [eval_rag](../evals/eval_rag.py) (5) | ✅ graders inside Self-RAG | ❌ | code: did the expected document come back? |
| [eval_routing](../evals/eval_routing.py) (6) | ✅ skill picker | ❌ | code: agent picked vs expected |
| [eval_developers](../evals/eval_developers.py) (7) | ✅ coding agent | ❌ | **hidden tests** (pytest) pass or fail |
| [eval_reviewer](../evals/eval_reviewer.py) (8) | ✅ reviewer | ❌ | code: approved vs `should` |
| [eval_end_to_end](../evals/eval_end_to_end.py) (9) | ✅ the whole team | ❌ | code: PR delivered, tests passed, criteria covered |

> **Only the Class 3 eval is "LLM-as-judge".** Everywhere else, the LLM is the **student** and
> **code** is the marker.

### When to use code vs an LLM judge

| Use code to mark when… | Use an LLM judge when… |
|---|---|
| there's a clear yes/no answer | quality is a judgement ("clear", "complete") |
| e.g. right agent? tests pass? blocked? | e.g. is this PRD good? is this summary faithful? |
| free, instant, 100% repeatable | costs money, can be wrong, so give it a rubric |

### How the LLM judge works: `judge()` in [eval_prd.py](../evals/eval_prd.py)

```python
prompt = prompt_hub.render("prd_judge", prd=..., reference=...)      # ① the marking prompt
v = llm.ask_json(prompt, mock=mock, purpose="judge:prd")              # ② the SAME llm.py hatch
scores = {k: v[k] for k in ("completeness", "testability", "edge_cases")}
score = sum(scores.values()) / 15                                     # ③ code turns it into a number
```

- It goes through **exactly the same** `llm.ask_json()` as the writer, with the same mock/real switch.
- **Without a key**, the mock judge uses simple rules: how many "must-mention" ideas appear, and
  whether every criterion is in Given / when / then form.
- **With a key**, a real LLM reads the PRD and the human reference PRD
  ([prd_golden.json](../evals/datasets/prd_golden.json)) and scores them using
  [prompts/prd_judge/v1.txt](../devcrew/prompts/prd_judge/v1.txt).

> ⚠️ An LLM judge can be wrong or biased. That's why it gets a **rubric** and a **human reference
> answer**, and why we use it to **compare** versions (critic off vs on) with the **same** judge.

---

## 8 · Three lines to remember

1. **All LLM calls go through one hatch**, `llm.ask()`: a real LLM if there's a key, the mock if
   not, and every call is counted and traced.
2. **The prompt is always built**; only the answerer changes. Add a key and the same code talks
   to a real model.
3. **Most evals are marked by code**; only the PRD eval uses an **LLM judge**, because "good
   writing" has no `assert`.
