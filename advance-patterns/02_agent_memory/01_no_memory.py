"""
DEMO 1 · The problem: an agent with NO memory
=============================================

An LLM is STATELESS. Every call starts from a blank page; it only knows what you send
it in that one request. Here we send each message on its own, the way a naive app might.

    Turn 1:  "My name is Priya..."   ->  the model replies politely
    Turn 2:  "What's my name?"       ->  it has no idea

Nothing is broken. This is simply how LLMs work. Memory is something WE have to build.

Run:   python 01_no_memory.py
"""

from langchain_core.messages import HumanMessage

from common import approx_tokens, banner, get_llm, note, say_ai, say_user

banner("DEMO 1 · No memory: every call starts from a blank page")
llm = get_llm()

for text in [
    "Hi! My name is Priya and I work at cynefo as a data engineer.",
    "What's my name?",
    "Where do I work?",
]:
    messages = [HumanMessage(text)]  # <- ONLY the current message is sent. No history.
    say_user(text)
    say_ai(llm.invoke(messages).content)
    note(f"model received {len(messages)} message, ~{approx_tokens(messages)} tokens")

print(
    "\n  Takeaway: the model only sees what is in THIS request (its context window).\n"
    "  To 'remember', the agent must put the right information back into the context.\n"
)
