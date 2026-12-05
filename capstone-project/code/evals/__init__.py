"""DevCrew evals: one per class, plus end-to-end and the scorecard (Class 10)."""

import json

from devcrew.config import DATASETS


def load(name: str):
    return json.loads((DATASETS / name).read_text(encoding="utf-8"))
