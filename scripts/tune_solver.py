#!/usr/bin/env python3
"""Score the T6 solver on the validation cells, to tune its settings without touching Core40.

Each validation record (data/gnn/val.jsonl, id "ag-1000:dut") is a cell of a gallery drawing:
its netlist comes from data/analog_canvas/analoggenie/netlists_spice.jsonl, its reference drawing
from data/schematics/analoggenie/<entry>.json, and its predictions from the --predictions file
(scripts/train_gnn.py predict --records data/gnn/val.jsonl). The cell is placed by the solver,
routed by the simple router and scored against its reference with the Core40 metrics:
valid, s_rel, s_orient, symmetry offset and mirrored pairs (pairs with label sym = 1), area,
labels, crossings and bends.

Settings come from configs/layout.json; --set KEY=VALUE overrides them. Cells run in parallel,
one CP-SAT worker each, so a run takes about (cells x time limit / processes) at most.

Example
-------
python scripts/tune_solver.py --sample 80 --set lambda_axis=10 pitch_y=100
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.agreement import check_validity, orientation_agreement, relation_agreement  # noqa: E402
from schemgen.metrics import layout_metrics, mirrored_pairs, symmetry_offsets  # noqa: E402
from schemgen.schematic import load_schematic  # noqa: E402
from schemgen.solver import SolverOptions, generate_from_positions, solve  # noqa: E402
from schemgen.spice import read_spice  # noqa: E402

KEYS = ("valid", "s_rel", "s_orient", "symmetry_offset", "mirrored_pairs", "area_norm", "labels", "crossings", "bends", "dropped", "seconds")


def _parse_value(value: str):
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def score_cell(job: tuple) -> dict:
    record, prediction, netlist_text, reference_path, options, placer, router_options = job
    entry, cell_name = record["id"].split(":", 1)
    netlist = read_spice(netlist_text, top=cell_name)
    reference = load_schematic(reference_path).cells[cell_name]
    if placer == "simple":  # the baseline: simple_layout as in the TASKS 0.5 row
        from schemgen.simple_layout import generate, place_from_predictions

        cells, orient = place_from_predictions(prediction)
        schematic, dropped, seconds = generate(netlist, record["id"], cells, orient), 0, 0.0
    else:
        positions, report = solve(netlist.top_cell, prediction, options)
        if router_options is None:
            schematic = generate_from_positions(netlist, record["id"], positions)
        else:
            from schemgen.router import schematic_from_devices
            from schemgen.simple_layout import place_symbol

            placed = [place_symbol(d.name, d.kind, d.pins, positions[k][:2], *positions[k][2:], model=d.model) for k, d in enumerate(netlist.top_cell.devices)]
            schematic = schematic_from_devices(netlist, record["id"], placed, router_options)
        dropped, seconds = len(report.dropped), report.seconds
    drawing = schematic.cells[netlist.top]
    heights = [d.box[3] - d.box[1] for d in drawing.devices if d.box[3] > d.box[1]]
    height = statistics.median(heights) if heights else 1.0
    names = record["graph"]["devices"]
    pairs = [(names[i], names[j]) for (i, j), v in zip(record["labels"]["pairs"], record["labels"]["sym"]) if v == 1]
    values = layout_metrics(drawing)
    offsets = symmetry_offsets(drawing, pairs, reference="box-center") if pairs else []
    mirrored = mirrored_pairs(drawing, pairs) if pairs else []
    return {
        "id": record["id"],
        "devices": len(names),
        "valid": 100.0 * (not check_validity(schematic, netlist)),
        "s_rel": relation_agreement(drawing, reference),
        "s_orient": orientation_agreement(drawing, reference),
        "symmetry_offset": statistics.fmean(offsets) / height if offsets else None,
        "mirrored_pairs": sum(mirrored) / len(mirrored) if mirrored else None,
        "area_norm": None if values["area"] is None else values["area"] / (height * height * len(drawing.devices)),
        "labels": len(drawing.labels),
        "crossings": values["crossings"],
        "bends": values["bends"],
        "dropped": dropped,
        "seconds": seconds,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--records", type=Path, default=PROJECT_ROOT / "data" / "gnn" / "val.jsonl")
    parser.add_argument("--predictions", type=Path, default=PROJECT_ROOT / "data" / "runs" / "supervised_balanced_s1" / "pred_val.json")
    parser.add_argument("--netlists", type=Path, default=PROJECT_ROOT / "data" / "analog_canvas" / "analoggenie" / "netlists_spice.jsonl")
    parser.add_argument("--drawings", type=Path, default=PROJECT_ROOT / "data" / "schematics" / "analoggenie")
    parser.add_argument("--placer", choices=["solver", "simple"], default="solver")
    parser.add_argument("--router", choices=["simple", "grid"], default="simple")
    parser.add_argument("--router-set", nargs="*", default=[], metavar="KEY=VALUE")
    parser.add_argument("--oracle", action="store_true", help="use the labels of the records instead of the predictions")
    parser.add_argument("--sample", type=int, default=0, help="score a fixed random subset of this many cells (0: all)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--set", nargs="*", default=[], metavar="KEY=VALUE")
    parser.add_argument("--processes", type=int, default=8)
    parser.add_argument("--name", default="", help="label of the summary line")
    parser.add_argument("--out", type=Path, help="write the rows as JSON")
    args = parser.parse_args()

    overrides = {key: _parse_value(value) for key, value in (item.split("=", 1) for item in args.set)}
    overrides.setdefault("workers", 1)  # one CP-SAT worker per process
    options = SolverOptions.from_config(args.config, **overrides)
    router_options = None
    if args.router == "grid":
        from schemgen.router import RouterOptions

        router_options = RouterOptions.from_config(args.config, **{k: _parse_value(v) for k, v in (i.split("=", 1) for i in args.router_set)})

    records = [json.loads(line) for line in args.records.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.sample:
        records = sorted(random.Random(args.seed).sample(records, min(args.sample, len(records))), key=lambda r: r["id"])
    if args.oracle:
        from schemgen.simple_layout import one_hot_prediction

        predictions = {r["id"]: one_hot_prediction(r) for r in records}
    else:
        predictions = {p["id"]: p for p in json.loads(args.predictions.read_text(encoding="utf-8"))}
    netlists = {}
    for line in args.netlists.read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            netlists[item["id"]] = item["netlist"]
    jobs = [(r, predictions[r["id"]], netlists[r["id"].split(":")[0]], args.drawings / f"{r['id'].split(':')[0]}.json", options, args.placer, router_options) for r in records]

    with ProcessPoolExecutor(max_workers=args.processes) as pool:
        rows = list(pool.map(score_cell, jobs))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"options": options.__dict__, "rows": rows}, indent=1) + "\n", encoding="utf-8")

    def mean(key):
        values = [row[key] for row in rows if row[key] is not None]
        return statistics.fmean(values) if values else float("nan")

    line = " ".join(f"{key} {mean(key):.3f}" if key not in ("labels", "crossings", "bends", "area_norm", "valid", "dropped", "seconds") else f"{key} {mean(key):.1f}" for key in KEYS)
    print(f"{args.name or ' '.join(args.set) or 'config'}: {len(rows)} cells | {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
