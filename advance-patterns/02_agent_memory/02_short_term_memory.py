"""
DEMO 2 · Short-term memory (thread-scoped) with a LangGraph checkpointer
========================================================================

Short-term memory = the conversation so far, inside ONE thread (one chat session).

LangGraph gives us this for free with a CHECKPOINTER:
  * after every step, the graph's state (the message list) is saved under a `thread_id`
  * on the next call with the same `thread_id`, the saved messages are loaded back
  * the whole history is sent to the LLM, so it "remembers"

We use InMemorySaver (in RAM, for demos). In production you'd swap in a database-backed
checkpointer (SQLite / Postgres / Redis). The graph code stays the same.

What this demo proves:
  1. Same thread  -> the agent remembers.
  2. New thread   -> blank page again. Short-term memory is PER THREAD.
  3. Back to the first thread -> the memory is still there.

Run:   python 02_short_term_memory.py          (scripted demo)
       python 02_short_term_memory.py --chat   (type your own messages; /new = new thread)
"""

import sys

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, END, MessagesState, StateGraph

from common import approx_tokens, banner, get_llm, note, say_ai, say_user

llm = get_llm()


# --- 1. One node: call the LLM with the WHOLE message history from state ---------------
def chatbot(state: MessagesState) -> dict:
    reply = llm.invoke(state["messages"])
    return {"messages": [reply]}  # MessagesState APPENDS this to the history


# --- 2. Build the graph and attach a checkpointer = short-term memory ------------------
builder = StateGraph(MessagesState)
builder.add_node("chatbot", chatbot)
builder.add_edge(START, "chatbot")
builder.add_edge("chatbot", END)
graph = builder.compile(checkpointer=InMemorySaver())


def chat(text: str, thread_id: str) -> None:
    config = {"configurable": {"thread_id": thread_id}}  # <- which conversation is this?
    say_user(text)
    result = graph.invoke({"messages": [HumanMessage(text)]}, config)
    say_ai(result["messages"][-1].content)
    history = graph.get_state(config).values["messages"]
    note(f"thread '{thread_id}': {len(history)} messages stored, ~{approx_tokens(history)} tokens sent next time")


if "--chat" in sys.argv:
    banner("DEMO 2 · Short-term memory, interactive (/new = new thread, /quit = exit)")
    thread_n = 1
    while (text := input("\n  You   : ").strip()) != "/quit":
        if text == "/new":
            thread_n += 1
            print(f"          [started thread-{thread_n}: a fresh conversation]")
            continue
        if text:
            config = {"configurable": {"thread_id": f"thread-{thread_n}"}}
            result = graph.invoke({"messages": [HumanMessage(text)]}, config)
            say_ai(result["messages"][-1].content)
    sys.exit()

banner("DEMO 2 · Short-term memory with a checkpointer")

print("\n--- Conversation A (thread-A) ---")
chat("Hi! My name is Priya and I work at cynefo as a data engineer.", "thread-A")
chat("What's my name?", "thread-A")

print("\n--- Conversation B (thread-B): a brand-new chat window ---")
chat("What's my name?", "thread-B")

print("\n--- Back to conversation A ---")
chat("Where do I work?", "thread-A")

print(
    "\n  Takeaways:\n"
    "   * Short-term memory = the message history, saved per thread_id by the checkpointer.\n"
    "   * A new thread starts empty. To remember ACROSS threads we need long-term memory (demo 4).\n"
    "   * Notice the token count grows every turn. That's the problem demo 3 solves.\n"
)
