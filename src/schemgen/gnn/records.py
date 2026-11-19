"""Reading the dataset files. No PyTorch, so the drawing and scoring scripts can use it too."""

from __future__ import annotations

import json
from pathlib import Path


def load_records(path: str | Path) -> list[dict]:
    """The records of one jsonl file written by scripts/build_gnn_dataset.py."""
    with Path(path).open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]
