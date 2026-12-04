"""Small printing helpers so every class looks the same on a projector."""

from __future__ import annotations

import textwrap


def banner(title: str) -> None:
    print("\n" + "=" * 78)
    print(f"  {title}")
    print("=" * 78)


def section(title: str) -> None:
    print(f"\n── {title} " + "─" * max(0, 74 - len(title)))


def step(label: str, text: str = "") -> None:
    print(f"  {label:<12} {text}")


def note(text: str) -> None:
    lines = textwrap.wrap(text, 72)
    for i, line in enumerate(lines):
        print(f"  {'💬' if i == 0 else '  '} {line}")


def box(title: str, body: str, width: int = 92) -> None:
    print(f"\n  ┌─ {title} " + "─" * max(0, width - len(title) - 3))
    for raw in body.rstrip().splitlines() or [""]:
        for line in textwrap.wrap(raw, width - 2, replace_whitespace=False, drop_whitespace=False) or [""]:
            print(f"  │ {line}")
    print("  └" + "─" * width)


def table(headers: list[str], rows: list[list], indent: int = 2) -> None:
    cells = [[str(h) for h in headers]] + [[str(c) for c in r] for r in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(headers))]
    pad = " " * indent
    print(pad + "  ".join(h.ljust(w) for h, w in zip(cells[0], widths)))
    print(pad + "  ".join("─" * w for w in widths))
    for r in cells[1:]:
        print(pad + "  ".join(c.ljust(w) for c, w in zip(r, widths)))


def pct(n: float, d: float) -> str:
    return f"{(100 * n / d):.0f}%" if d else "n/a"


def ask_human(question: str, auto: bool | None = None) -> tuple[bool, str]:
    """Human-in-the-loop prompt. Returns (approved, comment).

    auto=True / auto=False answers for you (used by evals and --yes)."""
    if auto is not None:
        print(f"  👤 {question} -> auto-{'approved' if auto else 'rejected'}")
        return auto, "" if auto else "auto-rejected"
    answer = input(f"  👤 {question}\n     [Enter = approve, or type a comment to request changes]: ").strip()
    if answer.lower() in {"", "y", "yes", "approve"}:
        return True, ""
    return False, answer
