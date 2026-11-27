"""
DEMO 3 · Managing the context window: full history vs trimming vs summarising
==============================================================================

Short-term memory has a catch: the history grows every turn. More tokens mean:
  * higher cost and slower replies
  * eventually you hit the model's context limit
  * "lost in the middle": models pay less attention to the middle of very long prompts

So agents MANAGE their working memory. We take one long, pre-recorded conversation
(the user's name is only mentioned in the very first message) and compare 3 strategies:

  1. FULL HISTORY   send everything        -> remembers, but expensive
  2. SLIDING WINDOW keep only the last N   -> cheap, but FORGETS the name
  3. SUMMARY + WINDOW  summarise old turns, keep the last N verbatim
                                           -> cheap AND remembers

Run:   python 03_context_window.py
"""

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from common import approx_tokens, banner, extract_facts, get_llm, note, say_ai, say_user

llm = get_llm()
WINDOW = 4  # how many recent messages to keep word-for-word

# A long, pre-recorded conversation. The name appears ONLY at the start.
history: list[BaseMessage] = [
    HumanMessage("Hi, my name is Priya and I work at cynefo as a data engineer."),
    AIMessage("Nice to meet you, Priya! How can I help?"),
]
for topic in [
    "Explain what a LangGraph checkpointer does",
    "How do I choose between SQLite and Postgres for checkpoints",
    "Give me three tips for writing good system prompts",
    "What is the difference between an agent and a workflow",
    "How should I log tool calls for debugging",
    "Suggest a folder structure for an agent project",
]:
    history += [HumanMessage(topic + "?"), AIMessage(f"(a long, helpful answer about: {topic.lower()} ...) " * 4)]

QUESTION = HumanMessage("Quick check: what's my name?")


# --- Strategy 1: send everything --------------------------------------------------------
def full_history(msgs: list[BaseMessage]) -> list[BaseMessage]:
    return msgs


# --- Strategy 2: keep only the last N messages -------------------------------------------
def sliding_window(msgs: list[BaseMessage]) -> list[BaseMessage]:
    return msgs[-WINDOW:]


# --- Strategy 3: summarise the older part, keep the recent part ---------------------------
def summarise(old: list[BaseMessage]) -> str:
    """Compress older messages into a few key facts. A real system asks the LLM to do this."""
    if getattr(llm, "is_mock", True):
        facts: dict[str, str] = {}
        for m in old:
            if isinstance(m, HumanMessage):
                facts.update(extract_facts(m.content))
        topics = [m.content.rstrip("?") for m in old[2:] if isinstance(m, HumanMessage)]
        lines = [f"- {k}: {v}" for k, v in facts.items()] + [f"- topics_discussed: {', '.join(topics)}"]
        return "\n".join(lines)
    prompt = (
        "Summarise this conversation as short bullet lines in the form '- key: value'. "
        "Keep every fact about the user (name, employer, role, preferences) and list topics discussed.\n\n"
        + "\n".join(f"{m.type}: {m.content}" for m in old)
    )
    return llm.invoke([HumanMessage(prompt)]).content


def summary_plus_window(msgs: list[BaseMessage]) -> list[BaseMessage]:
    old, recent = msgs[:-WINDOW], msgs[-WINDOW:]
    summary = summarise(old)
    print("          [summary of older messages:]")
    for line in summary.splitlines():
        print(f"            {line[:90]}")
    return [SystemMessage("Summary of the earlier conversation:\n" + summary)] + recent


banner("DEMO 3 · Managing the context window")
print(f"\n  The stored conversation has {len(history)} messages, ~{approx_tokens(history)} tokens.")
print("  The user's name appears ONLY in message #1.")

for name, strategy in [
    ("1. FULL HISTORY", full_history),
    (f"2. SLIDING WINDOW (last {WINDOW} messages)", sliding_window),
    (f"3. SUMMARY + WINDOW (summary + last {WINDOW})", summary_plus_window),
]:
    print(f"\n--- Strategy {name} ---")
    context = strategy(history) + [QUESTION]
    say_user(QUESTION.content)
    say_ai(llm.invoke(context).content)
    note(f"sent {len(context)} messages, ~{approx_tokens(context)} tokens")

print(
    "\n  Takeaways:\n"
    "   * Full history works but cost grows with every turn, and it will hit the context limit.\n"
    "   * A sliding window is cheap, but silently forgets important early facts.\n"
    "   * Summary + window keeps the important facts at a fraction of the tokens.\n"
    "   * Even a summary is lost when the session ends. For that we need long-term memory (demo 4).\n"
)
