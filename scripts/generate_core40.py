#!/usr/bin/env python3
"""Draw the 40 Core40 netlists with the simple placer and router (docs/GNN.md 7).

Modes
-----
--predictions FILE   GNN predictions (scripts/train_gnn.py predict)
--mode grid          no model: netlist order on a square grid, default orientations
--mode layered       no model: pin-aware supply-to-ground layers, barycenter ordering
--mode oracle        the labels of the reference drawings instead of predictions (needs --records):
                     the best that this placer and router can do
--gate-rule          set the gate side of predicted mirrored pairs from the placement
                     (schemgen.simple_layout.apply_gate_rule)

Writes <out>/<case>.json for each case. Score them with scripts/evaluate_gnn_core40.py.

Example
-------
python scripts/generate_core40.py --predictions runs/supervised_plain_s0/pred_core40.json --out data/schematics/core40-gnn
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.core40 import list_cases  # noqa: E402
from schemgen.gnn.records import load_records  # noqa: E402
from schemgen.layered_layout import generate_from_positions, layered_placement  # noqa: E402
from schemgen.schematic import save_schematic  # noqa: E402
from schemgen.simple_layout import apply_gate_rule, generate, one_hot_prediction, place_from_predictions, place_grid  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bench", type=Path, default=PROJECT_ROOT / "data" / "amschem" / "core40")
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--mode", choices=["gnn", "grid", "oracle", "layered"], default="gnn")
    parser.add_argument("--records", type=Path, default=PROJECT_ROOT / "data" / "gnn" / "test_core40.jsonl")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--gate-rule", action="store_true", help="set the gate side of predicted mirrored pairs (apply_gate_rule)")
    args = parser.parse_args()

    if args.mode == "gnn":
        if args.predictions is None:
            parser.error("--mode gnn needs --predictions")
        predictions = {p["id"]: p for p in json.loads(args.predictions.read_text(encoding="utf-8"))}
    elif args.mode == "oracle":
        predictions = {r["id"]: one_hot_prediction(r) for r in load_records(args.records)}
    else:
        predictions = {}

    args.out.mkdir(parents=True, exist_ok=True)
    count = 0
    for case in list_cases(args.bench):
        netlist = case.netlist()
        devices = netlist.top_cell.devices
        if args.mode == "layered":
            drawing = generate_from_positions(netlist, case.name, layered_placement(netlist.top_cell))
            save_schematic(drawing, args.out / f"{case.name}.json")
            count += 1
            continue
        if args.mode == "grid":
            cells, orient = place_grid(len(devices)), None
        else:
            prediction = predictions[case.name]
            if prediction["devices"] != [device.name for device in devices]:
                raise SystemExit(f"{case.name}: the prediction lists other devices than the netlist")
            cells, orient = place_from_predictions(prediction)
            if args.gate_rule:
                orient = apply_gate_rule(netlist.top_cell, prediction, cells, orient)
        save_schematic(generate(netlist, case.name, cells, orient), args.out / f"{case.name}.json")
        count += 1
    print(f"wrote {count} schematics to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
