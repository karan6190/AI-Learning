# Reflection pattern: the whole idea in easy language

> A plain-language guide to the reflection demo in this folder. Use it to understand the
> concept and the key code, and as notes when you explain it to others.
> For the full theory see [README.md](README.md).

---

## 1. The big idea in one line

**The AI writes something, a critic checks it, the AI rewrites it, and this repeats until it's good enough.**

It works like a **student and a teacher**:

```
Student writes essay  →  Teacher marks it with red pen  →  Student rewrites  →  Teacher checks again  →  ... until it passes
```

**Why it works:** spotting a mistake is easier than avoiding it in the first place. When you
point an AI at its draft and say "check this against these rules", it can usually see what's
wrong, even though it made those mistakes the first time.

---

## 2. The three building blocks

Every reflection system has three parts. If you remember only one thing, remember this.

| Part | Job | In our essay example |
|---|---|---|
| **1. Generator** (the writer) | Writes the draft, then rewrites it using the feedback | Writes the essay |
| **2. Critic** (the teacher) | Checks the draft against clear rules and lists what's wrong | Marks thesis, evidence, counter-argument, structure and style |
| **3. Stop rule** | Decides when to stop | Stop when the score is ≥ 4.0, or after 3 drafts |

Without a stop rule, the loop could go on forever.

```mermaid
flowchart LR
    T([Task]) --> G[Generator<br/>write / rewrite]
    G --> C[Critic<br/>check against rules]
    C -->|needs work| G
    C -->|good enough| E([Final essay])
```

---

## 3. The files

| File | What it is |
|---|---|
| [common.py](common.py) | The toolbox: the writer, the critic, the rules and the checks |
| [01_single_draft.py](01_single_draft.py) | No reflection: write once, done |
| [02_self_critique.py](02_self_critique.py) | The bad way: the AI checks its own work |
| [03_reflection_agent.py](03_reflection_agent.py) | The good way: the full writer ↔ critic loop |
| [04_compare.py](04_compare.py) | Scores all three side by side |

Run any of them with `python <file>`. No API key is needed, because a built-in mock AI is used.

---

## 4. The important code, piece by piece

All of these live in [common.py](common.py). The snippets below are simplified slightly so they're easier to read.

### Piece 1: the rules (the rubric)

```python
RUBRIC = {
    "thesis":    "The opening paragraph states a clear, arguable position.",
    "evidence":  "Each claim is backed by concrete specifics: examples, figures or named cases.",
    "counter":   "The essay addresses the strongest opposing view and answers it.",
    "structure": "Intro, body paragraphs and a conclusion...",
    "style":     "Concise and direct: no filler, clichés or vague intensifiers.",
}
```

**In easy words:** this is the teacher's marking sheet. We never ask the AI "is this good?",
because that question is too vague. We ask "does it have a clear opinion? Does it have evidence?"
**Clear rules give useful feedback.**

---

### Piece 2: the hard checks (facts, not opinions)

```python
def hard_checks(essay):
    if word count is not between 200 and 450               → problem
    if fewer than 4 paragraphs                             → problem
    if it uses filler words ("basically", "very", "a lot") → problem
```

**In easy words:** some things don't need an AI opinion. You can just **count** them. Python
counts the words and paragraphs, and the AI can't argue with that.

> 💡 *"A critic is only as good as its evidence. Measured facts beat opinions."*
> For code, the equivalent is running the tests.

---

### Piece 3: the writer's first draft

```python
def write_draft(task):
    prompt = f"{task}\n\nReturn only the essay..."
    return ask_llm(prompt)
```

**In easy words:** a normal, simple AI call. It's the student's first attempt.

---

### Piece 4: the critic (the most important part)

```python
def critique(task, essay):
    prompt = """You are a demanding writing tutor... Do not praise.
                Score it 1-5 on each rubric criterion...
                Return ONLY JSON..."""
```

The critic returns a **structured** answer, not a paragraph of chat:

```json
{
  "scores": {"thesis": 2, "evidence": 1, "counter": 1, "structure": 2, "style": 2},
  "issues": [
    {"criterion": "thesis", "severity": "major",
     "problem": "The opening never says whether companies should do it.",
     "fix": "State your position in the first paragraph."}
  ]
}
```

Then **the code** (not the AI) decides whether the essay passes:

```python
overall = sum(scores.values()) / len(scores)   # the average score
acceptable = overall >= 4.0 and no issue is "major"
```

**In easy words:**
- The critic is told to be **strict** ("do not praise"). Otherwise AIs tend to be too nice.
- Each issue says **what is wrong and how to fix it**. "Make it better" is useless feedback;
  "add evidence for your claim in paragraph 2" is useful.
- **JSON** means Python can read the answer and make decisions with it.
- **Python decides pass or fail** from the scores, so the AI never grades its own homework.

---

### Piece 5: the rewrite

```python
def revise(task, essay, feedback):
    prompt = f"""
    Original task (stay on it): {task}
    Your previous draft: {essay}
    Editor's notes: {feedback}
    Fix every MAJOR issue... If a note is wrong, ignore it.
    Do not invent statistics...
    """
```

**In easy words:** the writer gets three things:
1. **The original task**, so it doesn't drift off topic
2. **Its previous draft**, so it can edit instead of starting from zero
3. **The teacher's notes**, so it knows what to fix

Two safety lines are in there too:
- *"If a note is wrong, ignore it"*: the critic can be wrong, and the writer shouldn't blindly obey.
- *"Do not invent statistics"*: when told "add evidence", an AI may make numbers up.

---

### Piece 6: the bad way (self-critique), for contrast

```python
def self_review(task, essay):
    prompt = "Here is an essay you wrote. Review it and improve it if needed."
```

**In easy words:** no rules, no strict teacher, just "check your own work". Usually the AI says
*"looks great!"*, tidies a few words, and stops.

This is called the **rubber-stamp critic**: it approves everything. In our demo it only fixed the
wording, and the essay was still weak (2.0/5).

---

## 5. The loop itself ([03_reflection_agent.py](03_reflection_agent.py))

It's built with **LangGraph**, which is like drawing a flowchart in code:

```
START → generate → reflect ──(needs work & rounds left)──→ generate  (loop back)
                      │
                      └──(passed / 3 rounds / no change)──→ finalize → END
```

### The memory (State)

```python
class State(TypedDict):
    task: str        # the question (never changes)
    draft: str       # the current essay
    round: int       # draft number: 1, 2, 3...
    feedback: dict   # the latest critic report
    history: list    # every draft and its score
    stop_reason: str # why we stopped
```

**In easy words:** this is the shared notebook that every step reads and writes.

### The three steps (nodes)

**`generate`**: the writer.
```python
if round == 1:
    draft = write_draft(task)                  # first attempt
else:
    draft = revise(task, draft, feedback)      # rewrite using the notes
```

**`reflect`**: the teacher, and the stop decision.
```python
feedback = critique(task, draft)

if feedback["acceptable"]:        reason = "accepted"
elif draft didn't change:         reason = "no change"
elif round >= MAX_ROUNDS (3):     reason = "max rounds reached"
else:                             reason = ""   # keep going
```

**`finalize`**: hand in the best draft.
```python
best = the draft with the highest score in history
```

**Why "best" and not "last"?** Sometimes a rewrite makes things **worse**. Keeping the best one
protects you from that.

### The loop connection

```python
def should_continue(state):
    return "finalize" if state["stop_reason"] else "generate"
```

**In easy words:** "do we have a reason to stop? If yes, finish. If no, go back and rewrite."
**This one line is the reflection loop.**

---

## 6. What happens when you run it

| Round | What happened | Score |
|---|---|---|
| **Draft 1** | Vague, no opinion, no evidence, too short | 1.6 / 5 ❌ |
| Critic | Lists 7 problems with fixes | |
| **Draft 2** | Adds a clear opinion, evidence and a counter-argument | 3.6 / 5 ❌ |
| Critic | Still no proper conclusion, still too short | |
| **Draft 3** | Adds another paragraph and a real conclusion | 4.4 / 5 ✅ **stop** |

---

## 7. The cost (the honest trade-off)

From [04_compare.py](04_compare.py):

| Approach | Quality | AI calls |
|---|---|---|
| Single draft | 1.6 / 5 | 1 |
| Self-critique | 2.0 / 5 | 3 |
| **Reflection** | **4.4 / 5** | **6** |

**Better quality = more calls = more time and money.**

✅ **Use it for:** reports, important emails, code (where you can run tests), anything with clear quality rules.
❌ **Don't use it for:** chit-chat, simple lookups, or anything that must be instant.

---

## 8. Common problems and their fixes

| Problem | What it means | Fix in our code |
|---|---|---|
| **Rubber-stamp critic** | The critic always says "great!" | Strict critic persona, a rubric, hard checks |
| **Endless loop** | The critic always finds something | `MAX_ROUNDS = 3` |
| **Drift** | The essay wanders off topic | Always pass the original task |
| **Getting worse** | A rewrite breaks something | Return the best draft, not the last |
| **Made-up facts** | It invents numbers to satisfy "add evidence" | "Do not invent statistics" in the prompt |

---

## 9. Key words cheat sheet

| Word | Meaning |
|---|---|
| **Reflection** | The AI reviews and improves its own output in a loop |
| **Generator** | The part that writes and rewrites |
| **Critic / reflector** | The part that reviews against rules |
| **Rubric** | The list of rules the critic marks against |
| **Grounded critic** | A critic that uses real checks (counting, tests), not just opinion |
| **Stop condition** | The rule that ends the loop |
| **Rubber-stamp** | A critic that approves everything |
| **State** | The shared notebook in LangGraph that every step reads and writes |

---

## 10. The 60-second version to say out loud

> *"Normally an AI gives you its first draft. The reflection pattern adds a review-and-rewrite
> loop, like a student and a teacher.*
>
> *There are three parts: a **writer** that drafts and rewrites, a **critic** that marks the
> draft against clear rules, and a **stop rule** that says when it's good enough.*
>
> *The critic must be strict and specific, and it should use real checks where possible, like
> counting words or running tests. If you just ask the AI to check its own work, it usually says
> 'looks great' and changes nothing.*
>
> *In our demo, the essay went from 1.6 to 4.4 out of 5 in three rounds, but it took 6 AI calls
> instead of 1. So use reflection when quality matters more than speed, and always limit the
> number of rounds."*
