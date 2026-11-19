#!/usr/bin/env python3
"""Tables of the GNN experiments: mean and standard deviation over seeds (docs/GNN.md 9).

Reads data/runs/<config>_s<seed>/metrics.json (classifier scores) and
data/results/gnn/<config>_s<seed>.json (Core40 drawing scores), plus the baselines
data/results/gnn/{grid,oracle,amschem}.json when they exist. Prints Markdown and writes it to --out.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HEADS = ("orient", "rel", "h3", "v3", "sym")
DRAWING_KEYS = ("valid", "s_rel", "s_orient", "s_cross", "s_bend", "crossings_abs", "bends_abs", "symmetry_offset", "mirrored_pairs", "signal_flow")
ORDER = (
    "supervised_plain",
    "supervised_balanced",
    "frozen_generated_plain",
    "frozen_generated_balanced",
    "frozen_inbatch_plain",
    "frozen_random_plain",
    "finetune_generated_plain",
)


def fmt(values: list[float], digits: int = 3) -> str:
    values = [v for v in values if v is not None and v == v]
    if not values:
        return "-"
    if len(values) == 1:
        return f"{values[0]:.{digits}f}"
    return f"{statistics.fmean(values):.{digits}f} ± {statistics.stdev(values):.{digits}f}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=PROJECT_ROOT / "data" / "runs")
    parser.add_argument("--results", type=Path, default=PROJECT_ROOT / "data" / "results" / "gnn")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "docs" / "gnn_results.md")
    args = parser.parse_args()

    classifier = defaultdict(list)
    drawing = defaultdict(list)
    for metrics_file in sorted(args.runs.glob("*_s*/metrics.json")):
        match = re.match(r"(.+)_s(\d+)$", metrics_file.parent.name)
        if not match or match.group(1).startswith("pretrain"):
            continue
        config = match.group(1)
        classifier[config].append(json.loads(metrics_file.read_text()))
        summary_file = args.results / f"{metrics_file.parent.name}.json"
        if summary_file.exists():
            drawing[config].append(json.loads(summary_file.read_text()))
    baselines = {name: json.loads((args.results / f"{name}.json").read_text()) for name in ("grid", "oracle", "amschem") if (args.results / f"{name}.json").exists()}

    lines = ["## Classifier scores (macro-F1)", ""]
    for split, title in (("val", "Validation (held-out gallery cells)"), ("test_core40", "Test (Core40 references)")):
        lines += [f"### {title}", "", "| Config | seeds | " + " | ".join(HEADS) + " | mean |", "|---" * (len(HEADS) + 3) + "|"]
        for config in [c for c in ORDER if c in classifier]:
            runs = classifier[config]
            cells = [fmt([r[split][head]["macro_f1"] for r in runs]) for head in HEADS]
            lines.append(f"| {config} | {len(runs)} | " + " | ".join(cells) + f" | {fmt([r[split]['mean_macro_f1'] for r in runs])} |")
        lines.append("")

    lines += ["## Core40 drawings (simple placer and router), all 40 cases", ""]
    lines += ["| Method | " + " | ".join(DRAWING_KEYS) + " |", "|---" * (len(DRAWING_KEYS) + 1) + "|"]
    for name, summary in baselines.items():
        lines.append(f"| {name} | " + " | ".join(fmt([summary["All"].get(key)], 3 if key != "valid" else 1) for key in DRAWING_KEYS) + " |")
    for config in [c for c in ORDER if c in drawing]:
        rows = drawing[config]
        lines.append(f"| {config} | " + " | ".join(fmt([r["All"].get(key) for r in rows], 3 if key != "valid" else 1) for key in DRAWING_KEYS) + " |")
    lines.append("")

    lines += ["## Core40 S_rel and S_orient by tier", "", "| Method | Easy s_rel | Medium s_rel | Hard s_rel | Easy s_orient | Medium s_orient | Hard s_orient |", "|---|---|---|---|---|---|---|"]
    for name, summary in baselines.items():
        lines.append(f"| {name} | " + " | ".join(fmt([summary[t]["s_rel"]]) for t in ("Easy", "Medium", "Hard")) + " | " + " | ".join(fmt([summary[t]["s_orient"]]) for t in ("Easy", "Medium", "Hard")) + " |")
    for config in [c for c in ORDER if c in drawing]:
        rows = drawing[config]
        lines.append(f"| {config} | " + " | ".join(fmt([r[t]["s_rel"] for r in rows]) for t in ("Easy", "Medium", "Hard")) + " | " + " | ".join(fmt([r[t]["s_orient"] for r in rows]) for t in ("Easy", "Medium", "Hard")) + " |")
    text = "\n".join(lines) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
