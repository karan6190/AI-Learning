"""A local "Prompt Hub": prompts are versioned files, not strings buried in code (Class 3).

    devcrew/prompts/<name>/v1.txt, v2.txt, ...

get("prd_writer") returns the version named in PROMPT_VERSIONS (or "latest"), so switching
or rolling back a prompt is a one-line change, with no code change. Class 10 uses this to
test prompt v2 against the eval suite before "shipping" it.

Same idea as LangSmith Prompt Hub. If LANGSMITH_API_KEY is set, push_to_langsmith() uploads
these prompts so you can see them in the LangSmith UI (as in the Prompt Hub module).
"""

from __future__ import annotations

import os
from string import Template

from devcrew.config import PROMPTS

# Which version the app uses right now. "Promoting" a prompt = changing one line here.
PROMPT_VERSIONS = {"prd_writer": "v1"}


def versions(name: str) -> list[str]:
    return sorted(p.stem for p in (PROMPTS / name).glob("v*.txt"))


def get(name: str, version: str | None = None) -> tuple[str, str]:
    """Return (template_text, version). version=None -> the pinned version, else the latest."""
    available = versions(name)
    if not available:
        raise FileNotFoundError(f"no prompt called {name!r} in {PROMPTS}")
    v = version or PROMPT_VERSIONS.get(name) or available[-1]
    if v == "latest":
        v = available[-1]
    return (PROMPTS / name / f"{v}.txt").read_text(encoding="utf-8"), v


def render(name: str, version: str | None = None, **values) -> str:
    """Fill in a prompt. Templates use $placeholders, so JSON braces in prompts are safe."""
    text, _ = get(name, version)
    return Template(text).safe_substitute(**{k: str(v) for k, v in values.items()})


def push_to_langsmith() -> list[str]:
    """Optional: upload every prompt version to LangSmith Prompt Hub as devcrew-<name>."""
    if not os.getenv("LANGSMITH_API_KEY"):
        return ["LANGSMITH_API_KEY not set: skipped (prompts stay local)"]
    from langchain_core.prompts import PromptTemplate
    from langsmith import Client

    client, done = Client(), []
    for folder in sorted(p for p in PROMPTS.iterdir() if p.is_dir()):
        for v in versions(folder.name):
            text = (folder / f"{v}.txt").read_text(encoding="utf-8")
            tpl = PromptTemplate.from_template(Template(text).safe_substitute(), template_format="mustache")
            try:
                client.push_prompt(f"devcrew-{folder.name.replace('_', '-')}", object=tpl,
                                   description=f"DevCrew {folder.name} {v}")
                done.append(f"pushed devcrew-{folder.name} ({v})")
            except Exception as e:  # e.g. "nothing to commit" when unchanged
                done.append(f"devcrew-{folder.name} ({v}): {str(e)[:80]}")
    return done
