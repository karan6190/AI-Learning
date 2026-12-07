"""DevCrew evals: one per class, plus end-to-end and the scorecard (Class 10)."""

import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from devcrew.config import DATASETS


def load(name: str):
    return json.loads((DATASETS / name).read_text(encoding="utf-8"))
