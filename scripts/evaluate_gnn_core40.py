#!/usr/bin/env python3
"""Score Core40 drawings with the AMSchem scores and the layout metrics (docs/GNN.md 8).

For every case of the benchmark, the drawing <schematics>/<case>.json is scored with
`schemgen.agreement.score_case` (valid, s_cross, s_bend, s_rel, s_orient; METRICS 7) and
measured with `schemgen.metrics` (METRICS 3). Two metrics need facts of the reference:

- symmetry offset: the mirrored pairs of the reference (label sym = 1 of the dataset records),
  with box centres, divided by the median device height of the drawing so that drawings at
  different scales compare. 0 is a perfect mirror image about one vertical axis.
- signal flow: the input and output ports of the reference (GeometryIR subckt_ports).

Output: --out CSV with one row per case, and --summary JSON with the means per tier.

Example
-------
python scripts/evaluate_gnn_core40.py --schematics data/schematics/core40-gnn --out data/results/gnn.csv --summary data/results/gnn.json
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.agreement import TIERS, score_case, summarize  # noqa: E402
from schemgen.core40 import list_cases  # noqa: E402
from schemgen.gnn.records import load_records  # noqa: E402
from schemgen.metrics import layout_metrics, mirrored_pairs, signal_flow, symmetry_offsets  # noqa: E402
from schemgen.schematic import load_schematic  # noqa: E402

EXTRA = ("crossings_abs", "bends_abs", "wire_device_hits", "overlaps", "area_norm", "symmetry_offset", "mirrored_pairs", "signal_flow")


def reference_pairs(records: dict, case: str) -> list[tuple[str, str]]:
    record = records[case]
    names = record["graph"]["devices"]
    return [(names[i], names[j]) for (i, j), value in zip(record["labels"]["pairs"], record["labels"]["sym"]) if value == 1]


def device_height(drawing) -> float:
    heights = [d.box[3] - d.box[1] for d in drawing.devices if d.box[3] > d.box[1]]
    return statistics.median(heights) if heights else 1.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bench", type=Path, default=PROJECT_ROOT / "data" / "amschem" / "core40")
    parser.add_argument("--records", type=Path, default=PROJECT_ROOT / "data" / "gnn" / "test_core40.jsonl")
    parser.add_argument("--schematics", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()

    records = {record["id"]: record for record in load_records(args.records)}
    rows = []
    for case in list_cases(args.bench):
        netlist = case.netlist()
        reference = case.drawing(netlist)
        path = args.schematics / f"{case.name}.json"
        output = load_schematic(path) if path.exists() else None
        row, problems = score_case(output, reference, netlist, case.name)
        row.update(dict.fromkeys(EXTRA))
        if output is not None and not problems:
            drawing = output.cells[netlist.top]
            ref_drawing = reference.cells[netlist.top]
            values = layout_metrics(drawing)
            height = device_height(drawing)
            pairs = reference_pairs(records, case.name)
            offsets = symmetry_offsets(drawing, pairs, reference="box-center") if pairs else []
            mirrored = mirrored_pairs(drawing, pairs) if pairs else []
            inputs = [p.name for p in ref_drawing.ports if p.direction == "input"]
            outputs = [p.name for p in ref_drawing.ports if p.direction == "output"]
            row.update(
                crossings_abs=values["crossings"],
                bends_abs=values["bends"],
                wire_device_hits=values["wire_device_hits"],
                overlaps=values["overlaps"],
                area_norm=None if values["area"] is None else values["area"] / (height * height * len(drawing.devices)),
                symmetry_offset=statistics.fmean(offsets) / height if offsets else None,
                mirrored_pairs=sum(mirrored) / len(mirrored) if mirrored else None,
                signal_flow=signal_flow(drawing, inputs, outputs) if inputs and outputs else None,
            )
        for problem in problems[:3]:
            print(f"{case.name}: {problem}", file=sys.stderr)
        rows.append(row)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    keys = list(rows[0])
    with args.out.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    summary = summarize(rows)
    for tier in (*TIERS, "All"):
        group = [row for row in rows if tier == "All" or row["tier"] == tier]
        for key in EXTRA:
            values = [float(row[key]) for row in group if row[key] is not None]
            if tier in summary:
                summary[tier][key] = statistics.fmean(values) if values else None
    if args.summary:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    names = [name for name in (*TIERS, "All") if name in summary]
    print("".join(f"{'':18}" if i == 0 else "" for i in range(1)) + "".join(f"{name:>9}" for name in names))
    for key in ("valid", "s_cross", "s_bend", "s_rel", "s_orient", *EXTRA):
        cells = []
        for name in names:
            value = summary[name].get(key)
            cells.append(f"{'-':>9}" if value is None else f"{value:9.4f}" if key != "valid" else f"{value:9.1f}")
        print(f"{key:18}" + "".join(cells))
    return 0


if __name__ == "__main__":
    sys.exit(main())
