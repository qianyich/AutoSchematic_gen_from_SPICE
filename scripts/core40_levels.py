#!/usr/bin/env python3
"""Draw Core40 at Level 1 and at Level 2 from one GNN prediction file, score both, and draw the figures.

Level 1 is the plain GNN result: the predictions are placed by the simple placer and wired by the
simple router of `schemgen.simple_layout`. Level 2 is the optimized result: the same predictions
are placed by the T6 CP-SAT solver and wired by the T4 grid router, with the settings of --config.
Both levels use the same symbols, so a change of a symbol (such as the op-amp fix) shows in both.

Writes into --out:
    level1/<case>.json, level2/<case>.json    the drawings (FORMAT 2)
    solver_log_level2.json                     the status, objective and dropped constraints of each solve
    scores_<source>.csv, summary_<source>.json  scripts/evaluate_gnn_core40.py for every source
    labels.csv                                 per case and source: label texts, and net pieces that only a label joins
    summary.md                                 the mean scores of every source in two tables
    figures/<source>/<case>.svg, figures/index.html
                                                scripts/render_svg.py --compare, one row per case

The sources are the reference drawings, level1, level2 and each --extra source, in this order.
CP-SAT stops at a time limit, so a Level 2 drawing whose solve is FEASIBLE (not OPTIMAL) can differ
from run to run. summary.md gives the number of such solves.

Example
-------
An existing prediction file can be passed directly. Make one only for a new model:
python scripts/train_gnn.py predict --ckpt <best.pt of the model> --out data/runs/supervised_balanced_s1/pred_core40.json
python scripts/core40_levels.py --predictions data/runs/supervised_balanced_s1/pred_core40.json \\
    --out data/report/core40 --extra amschem=data/schematics/core40-amschem
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.connectivity import derive_nets  # noqa: E402
from schemgen.schematic import load_schematic  # noqa: E402

SCRIPTS = PROJECT_ROOT / "scripts"
LEVELS = {
    "level1": [],  # the simple placer and the simple router, the defaults of generate_core40.py
    "level2": ["--placer", "solver", "--router", "grid"],
}
AGREEMENT = [("s_cross", "S_cross"), ("s_bend", "S_bend"), ("s_rel", "S_rel"), ("s_orient", "S_orient")]
LAYOUT = [  # (key, row title, digits)
    ("crossings_abs", "crossings", 2),
    ("bends_abs", "bends", 1),
    ("label_texts", "label texts", 1),
    ("label_joins", "label joins", 2),
    ("symmetry_offset", "symmetry offset", 2),
    ("mirrored_pairs", "mirrored pairs", 2),
    ("area_norm", "area", 1),
]


def _round(value: float, digits: int) -> str:
    """Round half up, as the tables of the docs do (4.425 -> 4.43)."""
    return str(Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def run(script: str, *args: object) -> None:
    subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], check=True)


def label_counts(path: Path) -> tuple[int, int] | None:
    """(label texts, net pieces that only a label joins) of one drawing, or None when there is no drawing.

    The second number is the number of derived nets without the labels minus the number with them.
    A label that only names a net that wires already join counts in the first number only.
    """
    if not path.exists():
        return None
    schematic = load_schematic(path)
    drawing = schematic.cells[schematic.top]
    joined = len(derive_nets(drawing).nets)
    apart = len(derive_nets(replace(drawing, labels=[])).nets)
    return len(drawing.labels), apart - joined


def read_scores(out: Path, name: str) -> dict[str, dict[str, str]]:
    with (out / f"scores_{name}.csv").open(encoding="utf-8") as file:
        return {row["case"]: row for row in csv.DictReader(file)}


def mean(values: list[float]) -> tuple[float | None, int]:
    return (sum(values) / len(values) if values else None), len(values)


def summary_text(out: Path, sources: dict[str, Path], labels: dict[str, dict[str, tuple[int, int]]], predictions: Path) -> str:
    """Two Markdown tables: all cases, and only the cases with a valid reference."""
    scores = {name: read_scores(out, name) for name in sources}
    cases = list(scores["reference"])
    valid_reference = [case for case in cases if scores["reference"][case]["valid"] == "True"]

    def layout(name: str, key: str, among: list[str]) -> tuple[float | None, int]:
        if key in ("label_texts", "label_joins"):
            index = 0 if key == "label_texts" else 1
            return mean([labels[name][case][index] for case in among if case in labels.get(name, {})])
        rows = scores[name]
        return mean([float(rows[case][key]) for case in among if rows[case].get(key) not in (None, "")])

    def table(among: list[str], with_agreement: bool) -> list[str]:
        heads = [f"{name} ({sum(scores[name][c]['valid'] == 'True' for c in among)} valid)" for name in sources]
        lines = ["| metric | " + " | ".join(heads) + " |", "|---" * (len(sources) + 1) + "|"]
        if with_agreement:
            for key, title in AGREEMENT:
                cells = ["-" if name == "reference" else _round(json.loads((out / f"summary_{name}.json").read_text())["All"][key], 3)
                         for name in sources]
                lines.append(f"| {title} | " + " | ".join(cells) + " |")
        for key, title, digits in LAYOUT:
            cells = []
            for name in sources:
                if name == "reference" and key.startswith("label"):
                    cells.append("-")
                    continue
                value, n = layout(name, key, among)
                cells.append("-" if value is None else f"{_round(value, digits)}" + ("" if n == len(among) else f" (n={n})"))
            lines.append(f"| {title} | " + " | ".join(cells) + " |")
        return lines

    log = json.loads((out / "solver_log_level2.json").read_text(encoding="utf-8"))["cases"]
    feasible = sorted(case for case, report in log.items() if report["status"] != "OPTIMAL")
    text = [
        f"Predictions: `{predictions}`. Level 1: simple placer and simple router. Level 2: T6 solver and T4 grid router.",
        "",
        f"## All {len(cases)} cases",
        "",
        *table(cases, True),
        "",
        "S_ rows: every case, an invalid drawing scores 0. Other rows: valid drawings only, with n when it is not the number of cases.",
        "Symmetry offset and mirrored pairs use only the cases whose reference has a mirrored pair.",
        "The reference has no S_ scores, because it is the drawing the others are compared with. Its label rows are empty,",
        "because the converted references have no net labels.",
        "label texts: net labels per drawing. label joins: net pieces per drawing that only a label joins, that is,",
        "wires that a label replaces. A label that only names a wired net counts in label texts alone.",
        "",
        f"## The {len(valid_reference)} cases with a valid reference",
        "",
        *table(valid_reference, False),
        "",
        "These rows compare every source on the same cases.",
        "",
        f"Level 2 solves: {len(log) - len(feasible)} OPTIMAL and {len(feasible)} stopped at the time limit"
        + (f" ({', '.join(feasible)}). These drawings can differ from run to run." if feasible else "."),
    ]
    return "\n".join(text) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--predictions", type=Path, required=True, help="GNN predictions (scripts/train_gnn.py predict)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--bench", type=Path, default=PROJECT_ROOT / "data" / "amschem" / "core40")
    parser.add_argument("--records", type=Path, default=PROJECT_ROOT / "data" / "gnn" / "test_core40.jsonl")
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs" / "layout.json")
    parser.add_argument("--references", type=Path, default=PROJECT_ROOT / "data" / "schematics" / "core40")
    parser.add_argument("--extra", nargs="+", action="extend", default=[], metavar="NAME=FOLDER",
                        help="more drawings to score and draw, for example amschem=data/schematics/core40-amschem")
    args = parser.parse_args()

    extra: dict[str, Path] = {}
    taken = {"reference", *LEVELS}
    for item in args.extra:
        name, sep, folder = item.partition("=")
        if not sep or not name or name.lower() in taken or not Path(folder).is_dir():
            parser.error(f"--extra takes NAME=FOLDER with a new, non-empty NAME and an existing FOLDER, got {item!r}")
        taken.add(name.lower())
        extra[name] = Path(folder)
    for path in (args.predictions, args.records, args.config, args.bench, args.references):
        if not path.exists():
            parser.error(f"{path} does not exist")

    args.out.mkdir(parents=True, exist_ok=True)
    for level, flags in LEVELS.items():
        run("generate_core40.py", "--bench", args.bench, "--predictions", args.predictions, "--records", args.records,
            "--config", args.config, *flags, "--out", args.out / level)
    # Keep only drawings in the level folders: render_svg.py draws every JSON file of a folder.
    (args.out / "level2" / "solver_log.json").replace(args.out / "solver_log_level2.json")

    sources = {"reference": args.references, **{level: args.out / level for level in LEVELS}, **extra}
    for name, folder in sources.items():
        run("evaluate_gnn_core40.py", "--bench", args.bench, "--records", args.records, "--schematics", folder,
            "--out", args.out / f"scores_{name}.csv", "--summary", args.out / f"summary_{name}.json")

    cases = list(read_scores(args.out, "reference"))
    labels = {}
    with (args.out / "labels.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["source", "case", "label_texts", "label_joins"])
        for name, folder in sources.items():
            if name == "reference":
                continue
            labels[name] = {}
            for case in cases:
                counts = label_counts(folder / f"{case}.json")
                if counts is not None:
                    labels[name][case] = counts
                    writer.writerow([name, case, *counts])
    (args.out / "summary.md").write_text(summary_text(args.out, sources, labels, args.predictions), encoding="utf-8")
    run("render_svg.py", "--compare", *[f"{name}={folder}" for name, folder in sources.items()], "--out", args.out / "figures")
    print(f"wrote {args.out / 'summary.md'} and {args.out / 'figures' / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
